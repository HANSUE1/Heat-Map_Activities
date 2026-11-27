"""Pull events from USGS, NASA EONET, NASA FIRMS, GDACS, Smithsonian GVP, NWS, GDELT and city police portals
into the local store.

Idempotent: re-running replaces events it has seen. Schedule it every 15-60 min
(Windows Task Scheduler / cron), e.g.  python ingest.py --days 2 --gdelt-hours 1
"""
import argparse
import csv
import io
import json
import re
import ssl
import sys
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


def get(url, tries=3):
    for i in range(tries):
        try:  # GDACS is slow and sometimes stalls; a retry usually goes through
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90, context=TLS) as r:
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


def fetch_police(name, start):
    c = POLICE[name]
    q = urlencode({"$where": f"{c['time']} >= '{start:%Y-%m-%d}'", "$order": f"{c['time']} DESC", "$limit": SOCRATA_LIMIT})
    rows = json.loads(get(f"{c['url']}?{q}"))
    if len(rows) == SOCRATA_LIMIT:
        print(f"police-{name}: hit the {SOCRATA_LIMIT}-row cap, oldest rows dropped", file=sys.stderr)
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


def parse_gdelt_row(r):
    """One tab-separated row of a GDELT 2.0 export file (61 columns)."""
    cat = gdelt_category(r[28], r[26])
    # ActionGeo_Type 0 = none, 1 = country centroid: drop, they pile into fake national hotspots.
    if not cat or r[51] in ("0", "1") or not r[56] or not r[57]:
        return None
    return {
        "source": "gdelt", "source_id": r[0], "category": cat,
        "event_time": ts(datetime.strptime(r[59], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)),
        "lat": float(r[56]), "lng": float(r[57]), "title": headline(r[60]) or r[52], "detail": r[52], "url": r[60],
    }


GDELT = "https://data.gdeltproject.org/gdeltv2/"
# English stream, plus the translingual stream: news in 65 other languages, machine-translated by GDELT
GDELT_FEEDS = (("lastupdate.txt", ".export.CSV.zip"), ("lastupdate-translation.txt", ".translation.export.CSV.zip"))


def _gdelt_file(name):
    try:
        data = get(GDELT + name)
    except urllib.error.HTTPError:
        return []  # GDELT occasionally skips a 15-min slot
    z = zipfile.ZipFile(io.BytesIO(data))
    text = io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8", errors="replace")
    rows = (parse_gdelt_row(r) for r in csv.reader(text, delimiter="\t") if len(r) >= 61)
    return [r for r in rows if r]


def fetch_gdelt(hours):
    names = []
    for feed, suffix in GDELT_FEEDS:
        latest = get(GDELT + feed).split()[2].decode()
        t = datetime.strptime(latest.rsplit("/", 1)[1][:14], "%Y%m%d%H%M%S")
        names += [f"{t - timedelta(minutes=15 * i):%Y%m%d%H%M%S}{suffix}" for i in range(hours * 4)]
    with ThreadPoolExecutor(8) as pool:
        return [row for rows in pool.map(_gdelt_file, names) for row in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="window for USGS / EONET (default 30); FIRMS caps at 7 days, GDACS RSS is always ~7 days + ongoing")
    ap.add_argument("--gdelt-hours", type=int, default=168,
                    help="GDELT news backfill, 8 files per hour (default 168 = 7 days, matches the map's default range)")
    ap.add_argument("--min-mag", type=float, default=2.5, help="USGS minimum magnitude (default 2.5)")
    a = ap.parse_args()

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=a.days)
    jobs = {
        "usgs": lambda: fetch_usgs(start, end, a.min_mag),
        "eonet": lambda: fetch_eonet(start, end),
        "firms": lambda: fetch_firms(a.days),
        "gdacs": fetch_gdacs,
        "gvp": lambda: list(parse_gvp_rss(get(GVP_FEED))),
        "nws": lambda: list(parse_nws(json.loads(get(NWS_URL)))),
        "gdelt": lambda: fetch_gdelt(a.gdelt_hours),
        **{f"police-{n}": (lambda n=n: fetch_police(n, start)) for n in POLICE},
    }
    con = store.connect()
    failed = False
    for name, job in jobs.items():
        try:  # one broken feed must not stop the others
            print(f"{name}: {store.upsert(con, job())} events")
        except Exception as e:
            failed = True
            print(f"{name}: FAILED {type(e).__name__}: {e}", file=sys.stderr)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
