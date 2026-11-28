"""Pull events from USGS, NASA EONET, NASA FIRMS, GDACS, Smithsonian GVP, NWS, GDELT, city police portals
and social media (Mastodon, plus Bluesky, Reddit and Telegram when their env vars are set) into the local store.

Idempotent: re-running replaces events it has seen. Schedule it every 15-60 min
(Windows Task Scheduler / cron), e.g.  python ingest.py --days 2 --gdelt-hours 1
"""
import argparse
import base64
import csv
import html
import io
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlencode, urlparse

import store

UA = {"User-Agent": "heatmap-activities/0.1"}
try:  # Windows' store can reject newer Let's Encrypt chains (EONET); certifi's bundle accepts them
    import certifi
    TLS = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    TLS = None

EONET_CATS = {
    "wildfires": "disaster.wildfire",
    "severeStorms": "disaster.storm",
    "floods": "disaster.flood",
    "volcanoes": "disaster.volcano",
    "drought": "disaster.drought",
}
GDACS_CATS = {  # EQ left out: USGS covers earthquakes in more detail
    "TC": "disaster.storm",
    "FL": "disaster.flood",
    "VO": "disaster.volcano",
    "DR": "disaster.drought",
    "WF": "disaster.wildfire",
}
# CAMEO root event codes in GDELT. Root 18 (assault) is split by sub-code in gdelt_category.
GDELT_CATS = {
    "14": "civil.protest",
    "19": "conflict.armed",
    "20": "conflict.mass_violence",
}
GDELT_ASSAULT = (  # CAMEO 18x sub-codes; anything else under 18 stays crime.violent
    ("181", "crime.kidnapping"),  # abduct, hijack, take hostage
    ("1821", "crime.sexual"),
    ("1823", "crime.homicide"),   # kill by physical assault
    ("183", "crime.bombing"),     # suicide, car and other non-military bombing
    ("185", "crime.homicide"),    # attempted assassination
    ("186", "crime.homicide"),    # assassinate
)


def get(url, tries=3, headers=None, data=None):
    for i in range(tries):
        try:  # GDACS is slow and sometimes stalls; a retry usually goes through
            req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=90, context=TLS) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:  # 404 (missing GDELT slot) is final
                raise
        except (TimeoutError, ConnectionError):
            if i == tries - 1:
                raise


def ts(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def iso(s):
    """'2026-11-23T19:00:00Z' (EONET, UTC) -> store format."""
    return ts(datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=timezone.utc))


def centroid(ring):
    """(lng, lat) average of a GeoJSON polygon's outer ring."""
    return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)


# ---- USGS -------------------------------------------------------------------

def parse_usgs(fc):
    for f in fc["features"]:
        p, (lng, lat, _depth) = f["properties"], f["geometry"]["coordinates"]
        yield {
            "source": "usgs", "source_id": f["id"], "category": "disaster.earthquake",
            "event_time": ts(datetime.fromtimestamp(p["time"] / 1000, timezone.utc)),
            "lat": lat, "lng": lng, "title": p.get("place") or "Earthquake",
            "detail": f"M{p['mag']}" if p.get("mag") is not None else None, "url": p.get("url"),
        }


def fetch_usgs(start, end, min_mag):
    out = []
    while start < end:  # 30-day chunks keep each query under USGS's 20k-result cap
        stop = min(start + timedelta(days=30), end)
        url = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
               f"&starttime={start:%Y-%m-%dT%H:%M:%S}&endtime={stop:%Y-%m-%dT%H:%M:%S}&minmagnitude={min_mag}")
        out += parse_usgs(json.loads(get(url)))
        start = stop
    return out


# ---- NASA EONET -------------------------------------------------------------

def parse_eonet(data):
    for ev in data["events"]:
        cat = EONET_CATS.get(ev["categories"][0]["id"], "disaster.other")
        if ev["categories"][0]["id"] == "earthquakes":
            continue  # USGS covers these
        source, sid = "eonet", ev["id"]
        for s in ev.get("sources", []):
            q = parse_qs(urlparse(s.get("url", "")).query)
            if s["id"] == "GDACS" and "eventtype" in q and "eventid" in q:
                # use the GDACS feed's key, so both copies collapse into one row (EONET keeps 30 days, GDACS RSS ~7)
                source, sid = "gdacs", q["eventtype"][0] + q["eventid"][0]
        if not ev.get("geometry"):
            continue
        g = ev["geometry"][-1]  # latest position, so a storm track counts once
        if g["type"] == "Point":
            lng, lat = g["coordinates"][:2]
        else:  # Polygon: average of the outer ring
            lng, lat = centroid(g["coordinates"][0])
        mag = g.get("magnitudeValue")
        yield {
            "source": source, "source_id": sid, "category": cat, "event_time": iso(g["date"]),
            "lat": lat, "lng": lng, "title": ev["title"],
            "detail": f"{mag} {g.get('magnitudeUnit') or ''}".strip() if mag is not None else None,
            "url": (ev.get("sources") or [{}])[0].get("url") or ev.get("link"),
        }


def fetch_eonet(start, end):
    url = f"https://eonet.gsfc.nasa.gov/api/v3/events?status=all&start={start:%Y-%m-%d}&end={end:%Y-%m-%d}"
    return list(parse_eonet(json.loads(get(url))))


# ---- GDACS ------------------------------------------------------------------

# The SEARCH API (geteventlist) is often overloaded: 14-120 s per page, timeouts, 400s.
# These static RSS files are reliable. rss.xml = ongoing events, rss_7d.xml = last 7 days.
# History builds up in the store across scheduled runs instead of being backfilled.
GDACS_FEEDS = ("https://www.gdacs.org/xml/rss.xml", "https://www.gdacs.org/xml/rss_7d.xml")
GDACS_NS = {"gdacs": "http://www.gdacs.org", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}


def parse_gdacs_rss(xml):
    for it in ET.fromstring(xml).iter("item"):
        f = lambda path: it.findtext(path, namespaces=GDACS_NS)
        cat, lat, lng = GDACS_CATS.get(f("gdacs:eventtype")), f("geo:Point/geo:lat"), f("geo:Point/geo:long")
        if not cat or not lat or not lng:
            continue
        yield {
            "source": "gdacs", "source_id": f"{f('gdacs:eventtype')}{f('gdacs:eventid')}", "category": cat,
            "event_time": ts(parsedate_to_datetime(f("gdacs:fromdate"))), "lat": float(lat), "lng": float(lng),
            "title": f("title"), "detail": f"{f('gdacs:alertlevel')} alert", "url": f("link"),
        }


def fetch_gdacs():
    rows, errors = {}, []
    for url in GDACS_FEEDS:
        try:  # each feed stands alone: keep whatever arrived
            rows.update((r["source_id"], r) for r in parse_gdacs_rss(get(url)))
        except Exception as e:
            errors.append(f"{url}: {type(e).__name__}: {e}")
    if errors and not rows:
        raise RuntimeError("; ".join(errors))
    for err in errors:
        print(f"gdacs: partial, {err}", file=sys.stderr)
    return list(rows.values())


# ---- NASA FIRMS (satellite fire hotspots) -----------------------------------

# Public keyless files. The area API needs a MAP_KEY. Only 24h / 48h / 7d windows exist.
FIRMS_URL = "https://firms.modaps.eosdis.nasa.gov/data/active_fire/modis-c6.1/csv/MODIS_C6_1_Global_{}.csv"


def parse_firms(text, min_conf=80):
    for r in csv.DictReader(io.StringIO(text)):
        if int(r["confidence"]) < min_conf:  # low-confidence pixels are often sun glint or hot bare ground
            continue
        t = datetime.strptime(r["acq_date"] + r["acq_time"].zfill(4), "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
        yield {
            "source": "firms", "source_id": f"{r['satellite']}{r['acq_date']}{r['acq_time']}:{r['latitude']},{r['longitude']}",
            "category": "disaster.fire_hotspot", "event_time": ts(t),
            "lat": float(r["latitude"]), "lng": float(r["longitude"]), "title": "Satellite fire detection (MODIS)",
            "detail": f"{r['frp']} MW, {r['confidence']}% confidence", "url": "https://firms.modaps.eosdis.nasa.gov/map/",
        }


def fetch_firms(days):
    window = "24h" if days <= 1 else "48h" if days <= 2 else "7d"
    return list(parse_firms(get(FIRMS_URL.format(window)).decode()))


# ---- Smithsonian GVP weekly volcanic activity report -------------------------

GVP_FEED = "https://volcano.si.edu/news/WeeklyVolcanoRSS.xml"


def parse_gvp_rss(xml):
    for it in ET.fromstring(xml).iter("item"):
        point = it.findtext("{http://www.georss.org/georss}point")
        if not point:
            continue
        lat, lng = map(float, point.split())
        t = parsedate_to_datetime(it.findtext("pubDate"))
        guid = it.findtext("guid") or ""
        yield {  # the guid names the volcano, not the week: add the date so each weekly report is its own row
            "source": "gvp", "source_id": f"{guid.rsplit('#', 1)[-1]}:{t:%Y-%m-%d}", "category": "disaster.volcano",
            "event_time": ts(t), "lat": lat, "lng": lng, "title": it.findtext("title"),
            "detail": "Weekly volcanic activity report", "url": guid or it.findtext("link"),
        }


# ---- US National Weather Service alerts ---------------------------------------

NWS_URL = "https://api.weather.gov/alerts/active?status=actual&severity=Severe,Extreme"
NWS_STORM_WORDS = ("tornado", "thunderstorm", "hurricane", "tropical", "storm", "wind", "blizzard", "surge")


def nws_category(event):
    e = event.lower()
    if "flood" in e:
        return "disaster.flood"
    if "fire" in e:
        return "disaster.wildfire"
    return "disaster.storm" if any(w in e for w in NWS_STORM_WORDS) else "disaster.other"


def parse_nws(fc):
    for f in fc["features"]:
        g, p = f["geometry"], f["properties"]
        # shortcut: zone-only alerts (most watches/advisories) have no shape; each zone needs its own request.
        if not g:
            continue
        lng, lat = centroid(g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0])
        yield {
            "source": "nws", "source_id": p["id"], "category": nws_category(p["event"]),
            "event_time": ts(datetime.fromisoformat(p.get("onset") or p["sent"])), "lat": lat, "lng": lng,
            "title": p.get("headline") or p["event"], "detail": f"{p['event']}, {p['severity']}", "url": f.get("id"),
        }


# ---- City police incident data (Socrata open-data portals) -------------------

# Times are local wall-clock, so each city carries its standard UTC offset.
# shortcut: fixed standard offset, so summer times are 1 h off; switch to zoneinfo + tzdata if hours matter.
POLICE = {
    "chicago": {"label": "Chicago PD", "url": "https://data.cityofchicago.org/resource/ijzp-q8t2.json", "utc": -6,
                "time": "date", "type": "primary_type", "id": "id", "detail": "description"},
    "sf": {"label": "San Francisco PD", "url": "https://data.sf.gov/resource/wg3w-h783.json", "utc": -8,
           "time": "incident_datetime", "type": "incident_category", "id": "row_id", "detail": "incident_description"},
    "seattle": {"label": "Seattle PD", "url": "https://data.seattle.gov/resource/tazs-3rd5.json", "utc": -8,
                "time": "offense_date", "type": "offense_sub_category", "id": "offense_id",
                "detail": "nibrs_offense_code_description"},
    "montgomery-md": {"label": "Montgomery County (MD) PD", "url": "https://data.montgomerycountymd.gov/resource/icn6-v9z3.json",
                      "utc": -5, "time": "start_date", "type": "crimename2", "id": "incident_id", "detail": "crimename3"},
    "dallas": {"label": "Dallas PD", "url": "https://www.dallasopendata.com/resource/qv6i-rri7.json", "utc": -6,
               "time": "date1", "type": "nibrs_crime_category", "id": "servnumid", "detail": "nibrs_crime"},
}
SOCRATA_LIMIT = 50000
CRIME_WORDS = (  # matched against each city's offense name; first match wins, so specific words come first
    (None, ("non-criminal", "not a crime", "missing", "lost property", "recovered", "courtesy", "case closure", "impounded",
            "misplaced", "fire report", "collision", "suicide", "runaway", "miscellaneous", "traffic violation", "suspicious")),
    ("crime.homicide", ("homicide", "murder", "manslaughter")),
    ("crime.sexual", ("sex", "rape", "fondling")),
    ("crime.kidnapping", ("kidnap", "abduct", "trafficking")),
    ("crime.robbery", ("robbery",)),
    ("crime.violent", ("assault", "battery", "intimidation", "stalking")),
    ("crime.burglary", ("burglary", "breaking")),
    ("crime.vehicle_theft", ("motor vehicle theft",)),
    ("crime.theft", ("theft", "larceny", "shoplift", "stolen", "pocket", "purse")),
    ("crime.fraud", ("fraud", "deceptive", "forgery", "counterfeit", "embezz", "swindle", "extortion", "impersonat",
                     "brib", "hacking")),
    ("crime.vandalism", ("arson", "damage", "vandalism", "mischief", "destruction")),
    ("crime.drugs", ("drug", "narcotic")),
    ("crime.weapons", ("weapon", "concealed carry")),
)


def crime_category(offense):
    """Police offense name -> crime.* id, or None for non-crime reports (lost property, collisions...)."""
    o = (offense or "").lower()
    return next((cat for cat, words in CRIME_WORDS if any(w in o for w in words)), "crime.other")


def parse_police(name, rows):
    c = POLICE[name]
    tz = timezone(timedelta(hours=c["utc"]))
    for r in rows:
        loc = r.get("geocoded_column") or r  # Dallas nests its coordinates
        try:
            lat, lng = float(loc.get("latitude") or 0), float(loc.get("longitude") or 0)
        except ValueError:  # Seattle writes REDACTED for sensitive offenses
            continue
        cat = crime_category(r.get(c["type"]))
        if not cat or not lat or not lng or not r.get(c["time"]) or not r.get(c["id"]):  # 0,0 = not geocoded
            continue
        yield {
            "source": f"police-{name}", "source_id": r[c["id"]], "category": cat,
            "event_time": ts(datetime.fromisoformat(r[c["time"]][:19]).replace(tzinfo=tz)), "lat": lat, "lng": lng,
            "title": f"{(r.get(c['type']) or 'Incident').title()}, {c['label']}", "detail": r.get(c["detail"]),
            "url": c["url"].replace("/resource/", "/d/").removesuffix(".json"),
        }


def fetch_police(name, start, end=None):
    c = POLICE[name]
    where = f"{c['time']} >= '{start:%Y-%m-%d}'" + (f" AND {c['time']} < '{end:%Y-%m-%d}'" if end else "")
    rows = []
    while True:  # page past Socrata's per-request cap; :id keeps the order stable between pages
        q = urlencode({"$where": where, "$order": f"{c['time']} DESC, :id", "$limit": SOCRATA_LIMIT, "$offset": len(rows)})
        page = json.loads(get(f"{c['url']}?{q}"))
        rows += page
        if len(page) < SOCRATA_LIMIT:
            return list(parse_police(name, rows))


# ---- GDELT 2.0 events (news) -----------------------------------------------

def headline(url):
    """News URLs usually end in a headline slug: '/2026/11/police-arrest-two-after-stabbing.html' -> 'Police arrest two after stabbing'."""
    seg = max(urlparse(url or "").path.split("/"), key=len, default="")
    words = [w for w in re.split(r"[-_+.]+", re.sub(r"\.\w{2,5}$", "", seg)) if w and not w.isdigit()]
    return " ".join(words).capitalize() if len(words) >= 4 else None  # shorter slugs are usually ids, not headlines


def gdelt_category(root, code):
    if root == "18":
        return next((cat for prefix, cat in GDELT_ASSAULT if code.startswith(prefix)), "crime.violent")
    if code.startswith("173"):  # coerce > arrest, detain or charge with legal action
        return "crime.arrest"
    return GDELT_CATS.get(root)


# Column numbers of the fields used. GDELT 2.0 export files have 61 columns; 1.0 daily files (history) have 58.
GDELT2 = {"geo": 51, "place": 52, "lat": 56, "lng": 57, "time": 59, "url": 60, "fmt": "%Y%m%d%H%M%S", "min_articles": 0}
# shortcut: history keeps events covered by 10+ articles only, else one day adds ~30k rows; lower it if you want more
GDELT1 = {"geo": 49, "place": 50, "lat": 53, "lng": 54, "time": 1, "url": 57, "fmt": "%Y%m%d", "min_articles": 10}


def parse_gdelt_row(r, c=GDELT2):
    """One tab-separated row of a GDELT export file."""
    cat = gdelt_category(r[28], r[26])
    # ActionGeo_Type 0 = none, 1 = country centroid: drop, they pile into fake national hotspots.
    if not cat or r[c["geo"]] in ("0", "1") or not r[c["lat"]] or not r[c["lng"]] or int(r[33] or 0) < c["min_articles"]:
        return None
    return {
        "source": "gdelt", "source_id": r[0], "category": cat,
        "event_time": ts(datetime.strptime(r[c["time"]], c["fmt"]).replace(tzinfo=timezone.utc)),
        "lat": float(r[c["lat"]]), "lng": float(r[c["lng"]]), "title": headline(r[c["url"]]) or r[c["place"]],
        "detail": r[c["place"]], "url": r[c["url"]],
    }


GDELT = "https://data.gdeltproject.org/gdeltv2/"
# English stream, plus the translingual stream: news in 65 other languages, machine-translated by GDELT
GDELT_FEEDS = (("lastupdate.txt", ".export.CSV.zip"), ("lastupdate-translation.txt", ".translation.export.CSV.zip"))


def _gdelt_file(name, base=GDELT, cols=GDELT2):
    try:
        data = get(base + name)
    except urllib.error.HTTPError:
        return []  # GDELT occasionally skips a 15-min slot
    z = zipfile.ZipFile(io.BytesIO(data))
    text = io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8", errors="replace")
    rows = (parse_gdelt_row(r, cols) for r in csv.reader(text, delimiter="\t") if len(r) > cols["url"])
    return [r for r in rows if r]


GDELT1_START = datetime(2013, 4, 1, tzinfo=timezone.utc)  # first daily 1.0 file with source URLs


def fetch_gdelt_days(start, end):
    """History from GDELT 1.0 daily files (~10 MB download per day). Older monthly/yearly files have no URLs: skipped."""
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    names = [f"{d:%Y%m%d}.export.CSV.zip" for d in days if d >= GDELT1_START]
    with ThreadPoolExecutor(4) as pool:
        return [row for rows in pool.map(lambda n: _gdelt_file(n, "https://data.gdeltproject.org/events/", GDELT1), names)
                for row in rows]


def fetch_gdelt(hours):
    names = []
    for feed, suffix in GDELT_FEEDS:
        latest = get(GDELT + feed).split()[2].decode()
        t = datetime.strptime(latest.rsplit("/", 1)[1][:14], "%Y%m%d%H%M%S")
        names += [f"{t - timedelta(minutes=15 * i):%Y%m%d%H%M%S}{suffix}" for i in range(hours * 4)]
    with ThreadPoolExecutor(8) as pool:
        return [row for rows in pool.map(_gdelt_file, names) for row in rows]


# ---- Social media -------------------------------------------------------------

# Facebook, Instagram and X have no free public post search, so they are not pulled.
# Search word -> kind; the category is "social.<kind>" or "headline.<kind>". A post is placed by its own
# coordinates (a map link or location share), else by a city name in its text (GeoNames). Unplaced posts are dropped.
SOCIAL_WORDS = {
    "earthquake": "disaster", "wildfire": "disaster", "flood": "disaster",
    "hurricane": "disaster", "typhoon": "disaster", "tornado": "disaster",
    "protest": "unrest", "riot": "unrest", "airstrike": "unrest",
    "shooting": "crime", "stabbing": "crime", "bombing": "crime",
}
# headlines are filtered locally, so they can afford a longer list than the per-word social searches
NEWS_WORDS = {**SOCIAL_WORDS, "tsunami": "disaster", "landslide": "disaster", "cyclone": "disaster", "eruption": "disaster",
              "blaze": "disaster", "clashes": "unrest", "demonstrators": "unrest", "shelling": "unrest",
              "gunman": "crime", "murder": "crime", "kidnap": "crime", "explosion": "crime", "robbery": "crime"}
MASTODON = "https://mastodon.social"
GEONAMES_URL = "https://download.geonames.org/export/dump/cities15000.zip"
GEONAMES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cities15000.txt")
# City names that are also everyday or title-case words ("Police" is a town in Poland, "Man" one in Ivory Coast)
PLACE_STOP = {"police", "mobile", "reading", "nice", "split", "bath", "most", "mission", "hope", "union", "independence",
              "enterprise", "normal", "paradise", "liberty", "orange", "university", "central", "republic", "best",
              "deal", "march", "marina", "sale", "breaking", "update", "video", "live", "news", "flood", "riot"}
COORDS = re.compile(r"(?:[?&](?:q|ll|query)=|/@|#map=\d+/|geo:)(-?\d{1,2}\.\d+)(?:,|%2C|/)\s*(-?\d{1,3}\.\d+)")
_gazetteer = None


def strip_html(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())


def gazetteer():
    """lowercase city name -> (population, lat, lng, name); the largest city wins a shared name."""
    global _gazetteer
    if _gazetteer is None:
        if not os.path.exists(GEONAMES_FILE):  # ~3 MB zip, downloaded once
            with zipfile.ZipFile(io.BytesIO(get(GEONAMES_URL))) as z, open(GEONAMES_FILE, "wb") as f:
                f.write(z.read("cities15000.txt"))
        _gazetteer = {}
        with open(GEONAMES_FILE, encoding="utf-8") as f:
            for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                city = (int(r[14] or 0), float(r[4]), float(r[5]), r[1])
                for name in {r[1].lower(), r[2].lower()}:
                    if len(name) >= 4 and name not in PLACE_STOP and city > _gazetteer.get(name, (-1,)):
                        _gazetteer[name] = city
    return _gazetteer


def locate(text, raw=""):
    """(lat, lng, how) from coordinates in the post (raw may hold links or HTML), else from a city name, else None."""
    for lat, lng in COORDS.findall(raw + " " + text):
        if abs(float(lat)) <= 90 and abs(float(lng)) <= 180:
            return float(lat), float(lng), "geotagged"
    # shortcut: capitalized Latin-script names only, biggest city wins; lowercase or non-Latin names are missed
    words = re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", text)
    gaz, best = gazetteer(), None
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            seq = words[i:i + n]
            city = all(w[0].isupper() for w in seq) and gaz.get(" ".join(seq).lower())
            if city and (best is None or city > best):
                best = city
    return (best[1], best[2], f"placed by name: {best[3]}") if best else None


def social_row(source, sid, cat, when, text, url, raw=""):
    loc = text and locate(text, raw)
    if not loc:
        return None
    return {"source": source, "source_id": sid, "category": cat, "event_time": when, "lat": loc[0], "lng": loc[1],
            "title": text[:200], "detail": loc[2], "url": url}


def dedup(rows):
    return list({r["source_id"]: r for r in rows if r}.values())  # one post can match several search words


def parse_mastodon(statuses, cat):
    for s in statuses:
        yield social_row("mastodon", s["uri"], cat, iso(s["created_at"]), strip_html(s["content"]),
                         s.get("url") or s["uri"], s["content"])


def fetch_mastodon():
    return dedup(r for w, kind in SOCIAL_WORDS.items()
                 for r in parse_mastodon(json.loads(get(f"{MASTODON}/api/v1/timelines/tag/{w}?limit=40")), f"social.{kind}"))


def parse_bluesky(posts, cat):
    for p in posts:
        rec = p["record"]
        link = ((rec.get("embed") or {}).get("external") or {}).get("uri", "")
        yield social_row("bluesky", p["uri"], cat, iso(p["indexedAt"]), " ".join(rec.get("text", "").split()),
                         f"https://bsky.app/profile/{p['author']['handle']}/post/{p['uri'].rsplit('/', 1)[-1]}", link)


def fetch_bluesky(handle, app_password):
    # search needs a login: use an app password (Bluesky Settings > Privacy and security > App passwords)
    body = json.dumps({"identifier": handle, "password": app_password}).encode()
    jwt = json.loads(get("https://bsky.social/xrpc/com.atproto.server.createSession", tries=1, data=body,
                         headers={"Content-Type": "application/json"}))["accessJwt"]
    auth = {"Authorization": f"Bearer {jwt}"}
    return dedup(r for w, kind in SOCIAL_WORDS.items() for r in parse_bluesky(json.loads(get(
        f"https://bsky.social/xrpc/app.bsky.feed.searchPosts?{urlencode({'q': w, 'sort': 'latest', 'limit': 100})}",
        headers=auth))["posts"], f"social.{kind}"))


def parse_reddit(listing, cat):
    for c in listing["data"]["children"]:
        d = c["data"]
        if d.get("over_18"):
            continue
        yield social_row("reddit", d["id"], cat, ts(datetime.fromtimestamp(d["created_utc"], timezone.utc)),
                         " ".join(d["title"].split()), "https://www.reddit.com" + d["permalink"],
                         f"{d.get('url', '')} {d.get('selftext', '')}")


def fetch_reddit(client_id, secret):
    # app-only OAuth: create a "script" app at https://www.reddit.com/prefs/apps
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    token = json.loads(get("https://www.reddit.com/api/v1/access_token", tries=1, data=b"grant_type=client_credentials",
                           headers={"Authorization": f"Basic {basic}"}))["access_token"]
    auth = {"Authorization": f"Bearer {token}"}
    return dedup(r for w, kind in SOCIAL_WORDS.items() for r in parse_reddit(json.loads(get(
        f"https://oauth.reddit.com/search?{urlencode({'q': w, 'sort': 'new', 't': 'week', 'limit': 100})}",
        headers=auth)), f"social.{kind}"))


_WORD_RE = re.compile("|".join(rf"\b({re.escape(w)})" for w in NEWS_WORDS), re.I)  # \b: "riot" must not match "patriot"


def word_kind(text, words=SOCIAL_WORDS):
    """'disaster' / 'unrest' / 'crime' for the first search word in the text, else None."""
    return next((words[w] for m in _WORD_RE.finditer(text) if (w := m.group(m.lastindex).lower()) in words), None)


def parse_telegram(page):
    """Public channel web preview (t.me/s/<channel>): ~20 newest posts, kept only if they use a search word."""
    for chunk in page.split('data-post="')[1:]:
        post = chunk.split('"', 1)[0]
        m = re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', chunk, re.S)
        when = re.search(r'<time datetime="([^"]+)"', chunk)
        text = strip_html(m.group(1)) if m else ""
        kind = word_kind(text)
        if kind and when:
            yield social_row("telegram", post, f"social.{kind}", ts(datetime.fromisoformat(when.group(1))), text,
                             f"https://t.me/{post}", chunk)


def fetch_telegram(channels):
    return dedup(r for ch in channels if ch.strip() for r in parse_telegram(get(f"https://t.me/s/{ch.strip()}").decode()))


# ---- News headlines (RSS) ----------------------------------------------------

# Google News search aggregates thousands of outlets. One query per kind and edition, ~100 newest items each.
# shortcut: English editions only, since the search words and the city matching are English; add editions as needed.
GNEWS_EDITIONS = ("US", "GB", "IN", "AU", "CA", "PH", "NG", "ZA", "KE", "SG")
# Outlet feeds read directly. Each stands alone: a dead URL is logged, the rest still load. Add any RSS/Atom feed here.
NEWS_FEEDS = {
    "bbc": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "aljazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "guardian": "https://www.theguardian.com/world/rss",
    "nyt": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
    "npr": "https://feeds.npr.org/1004/rss.xml",
    "dw": "https://rss.dw.com/rdf/rss-en-all",
    "france24": "https://www.france24.com/en/rss",
    "un-news": "https://news.un.org/feed/subscribe/en/news/all/rss.xml",
    "abc-au": "https://www.abc.net.au/news/feed/51120/rss.xml",
    "cbc": "https://www.cbc.ca/webfeed/rss/rss-world",
}


def parse_feed(xml):
    """RSS 2.0, RSS 1.0 (RDF) or Atom -> (title, link, utc time, summary). Namespaces are ignored."""
    def text(el, *names):
        for c in el:
            if c.tag.rsplit("}", 1)[-1] in names:
                return (c.text or c.get("href") or "").strip()
        return ""
    for el in ET.fromstring(xml).iter():
        if el.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        when = text(el, "pubDate", "date", "published", "updated")
        try:
            t = parsedate_to_datetime(when) if when[:1].isalpha() else datetime.fromisoformat(when.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        yield text(el, "title"), text(el, "link", "guid"), ts(t), strip_html(text(el, "description", "summary"))


def parse_news(xml, source):
    for title, link, when, summary in parse_feed(xml):
        title = " ".join(title.split())
        kind = word_kind(f"{title} {summary}", NEWS_WORDS)
        loc = kind and locate(f"{title}. {summary}")
        if loc:  # Google lists one story per edition under different links, so its id is the "Headline - Outlet" title
            yield {"source": source, "source_id": title.lower() if source == "google-news" else link or title,
                   "category": f"headline.{kind}", "event_time": when, "lat": loc[0], "lng": loc[1],
                   "title": title[:200], "detail": loc[2], "url": link}


def fetch_google_news(when, editions=GNEWS_EDITIONS):
    """when: a Google date operator, 'when:7d' or 'after:2005-01-01 before:2005-02-01'."""
    urls = []
    for kind in ("disaster", "unrest", "crime"):
        q = " OR ".join(w for w, k in NEWS_WORDS.items() if k == kind) + " " + when
        urls += [f"https://news.google.com/rss/search?{urlencode({'q': q, 'hl': 'en-' + ed, 'gl': ed, 'ceid': ed + ':en'})}"
                 for ed in editions]
    with ThreadPoolExecutor(4) as pool:
        return dedup(r for page in pool.map(get, urls) for r in parse_news(page, "google-news"))


def fetch_news_feeds():
    rows = []
    for name, url in NEWS_FEEDS.items():
        try:  # one dead feed must not drop the others
            rows += parse_news(get(url, tries=1), f"rss-{name}")
        except Exception as e:
            print(f"news-feeds: {name} failed, {type(e).__name__}: {e}", file=sys.stderr)
    return dedup(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="window for USGS / EONET (default 30); FIRMS caps at 7 days, GDACS RSS is always ~7 days + ongoing")
    ap.add_argument("--gdelt-hours", type=int, default=168,
                    help="GDELT news backfill, 8 files per hour (default 168 = 7 days, matches the map's default range)")
    ap.add_argument("--min-mag", type=float, default=2.5, help="USGS minimum magnitude (default 2.5)")
    ap.add_argument("--every", type=float, metavar="MIN",
                    help="keep running: after the first pull, pull the last day again every MIN minutes (Ctrl+C stops)")
    ap.add_argument("--since", type=lambda v: datetime.fromisoformat(v).replace(tzinfo=timezone.utc), metavar="YYYY-MM-DD",
                    help="backfill history from this date, one month at a time, newest month first, then do the normal pull")
    ap.add_argument("--history", default="usgs,eonet,google-news", metavar="LIST",
                    help="sources for --since (default usgs,eonet,google-news). Heavy extras: police (5 US cities, "
                         "Chicago from 2001, ~4 GB), gdelt (news events from 2013-04, ~10 MB download per day)")
    a = ap.parse_args()
    failed = backfill(a.since, a.history.split(","), a.min_mag) if a.since else False
    failed = run(a.days, a.gdelt_hours, a.min_mag) or failed
    while a.every:  # live mode: short windows, the upserts make repeats harmless
        time.sleep(a.every * 60)
        print(f"--- {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC")
        run(1, 1, a.min_mag)
    sys.exit(1 if failed else 0)


HISTORY = {  # source -> pull of one past window [start, end)
    "usgs": lambda s, e, mag: fetch_usgs(s, e, mag),
    "eonet": lambda s, e, mag: fetch_eonet(s, e),
    # shortcut: US edition only for history (3 requests a month); add editions if Google allows the extra load
    "google-news": lambda s, e, mag: fetch_google_news(f"after:{s:%Y-%m-%d} before:{e:%Y-%m-%d}", ("US",)),
    "police": lambda s, e, mag: [r for n in POLICE for r in fetch_police(n, s, e)],
    "gdelt": lambda s, e, mag: fetch_gdelt_days(s, e),
}


def months(since, until):
    """Calendar-month windows from until back to since, newest first: a stopped backfill still has the recent years."""
    start = datetime(until.year, until.month, 1, tzinfo=timezone.utc)
    end = until
    while end > since:
        yield max(start, since), end
        end, start = start, (start - timedelta(days=1)).replace(day=1)


def backfill(since, names, min_mag):
    """Store history month by month, so memory stays small and progress shows. Returns True if any month failed."""
    bad = [n for n in names if n not in HISTORY]
    if bad:
        sys.exit(f"--history: unknown {bad}, pick from {list(HISTORY)}")
    con, failed = store.connect(), False
    for s, e in months(since, datetime.now(timezone.utc)):
        for name in names:
            try:  # a failed month is logged; re-run with --since to fill it, repeats are harmless
                print(f"{name} {s:%Y-%m}: {store.upsert(con, HISTORY[name](s, e, min_mag))} events")
            except Exception as ex:
                failed = True
                print(f"{name} {s:%Y-%m}: FAILED {type(ex).__name__}: {ex}", file=sys.stderr)
    con.close()
    return failed


def run(days, gdelt_hours, min_mag):
    """One pull of every feed into the store. Returns True if any feed failed."""
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    jobs = {
        "usgs": lambda: fetch_usgs(start, end, min_mag),
        "eonet": lambda: fetch_eonet(start, end),
        "firms": lambda: fetch_firms(days),
        "gdacs": fetch_gdacs,
        "gvp": lambda: list(parse_gvp_rss(get(GVP_FEED))),
        "nws": lambda: list(parse_nws(json.loads(get(NWS_URL)))),
        "gdelt": lambda: fetch_gdelt(gdelt_hours),
        **{f"police-{n}": (lambda n=n: fetch_police(n, start)) for n in POLICE},
        "mastodon": fetch_mastodon,
        "google-news": lambda: fetch_google_news(f"when:{min(days, 7)}d"),
        "news-feeds": fetch_news_feeds,
    }
    env = os.environ.get
    optional = {  # job -> (env vars it needs, job)
        "bluesky": (("BSKY_HANDLE", "BSKY_APP_PASSWORD"), lambda: fetch_bluesky(env("BSKY_HANDLE"), env("BSKY_APP_PASSWORD"))),
        "reddit": (("REDDIT_CLIENT_ID", "REDDIT_SECRET"), lambda: fetch_reddit(env("REDDIT_CLIENT_ID"), env("REDDIT_SECRET"))),
        "telegram": (("TELEGRAM_CHANNELS",), lambda: fetch_telegram(env("TELEGRAM_CHANNELS").split(","))),
    }
    for name, (needs, job) in optional.items():
        if all(env(v) for v in needs):
            jobs[name] = job
        else:
            print(f"{name}: skipped, set {' and '.join(needs)}")
    con = store.connect()
    failed = False
    for name, job in jobs.items():
        try:  # one broken feed must not stop the others
            print(f"{name}: {store.upsert(con, job())} events")
        except Exception as e:
            failed = True
            print(f"{name}: FAILED {type(e).__name__}: {e}", file=sys.stderr)
    con.close()
    return failed


if __name__ == "__main__":
    main()
