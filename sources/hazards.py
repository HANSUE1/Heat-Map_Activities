"""Natural hazards in and around the Philippines: USGS and EMSC earthquakes, NASA EONET, GDACS, NASA FIRMS hotspots,
Smithsonian GVP volcanoes, and severe official warnings from the IFRC Alert Hub (PAGASA's among them)."""
import csv
import io
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlencode, urlparse

from region import LAT_BOX, LNG_BOX

from .common import centroid, each, get, iso, join, strip_html, timed, ts

# earthquake searches ask only for the Philippine area (region.py's box); region.keep trims the rest
BOX = {"minlatitude": LAT_BOX[0], "maxlatitude": LAT_BOX[1], "minlongitude": LNG_BOX[0], "maxlongitude": LNG_BOX[1]}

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


def date_only(dt, category):
    """True when a time is really just a date: midnight on the dot, or a wildfire or flood on the hour (GDACS dates its
    floods 00:00 or 01:00). Storm advisories at 06:00 or 12:00 are real times and stay exact."""
    on_hour = dt.minute == 0 and dt.second == 0
    return on_hour and (dt.hour == 0 or category in ("disaster.wildfire", "disaster.flood"))


# ---- USGS ----------------------------------------------------------------------

def parse_usgs(fc):
    for f in fc["features"]:
        p, (lng, lat, depth) = f["properties"], f["geometry"]["coordinates"]
        place = p.get("place") or ""
        yield {
            "source": "usgs", "source_id": f["id"], "category": "disaster.earthquake",
            "event_time": ts(datetime.fromtimestamp(p["time"] / 1000, timezone.utc)), "time_kind": "occurred",
            "lat": lat, "lng": lng, "title": p.get("title") or place or "Earthquake",
            "place": place or None, "country": place.rsplit(", ", 1)[-1] if ", " in place else None,
            "severity": f"M{p['mag']}" if p.get("mag") is not None else None,
            "detail": join(f"Depth {depth:.0f} km" if depth is not None else None,
                           f"PAGER alert: {p['alert']}" if p.get("alert") else None,
                           "Tsunami possible" if p.get("tsunami") else None,
                           f"Felt by {p['felt']} people" if p.get("felt") else None,
                           p.get("status") and f"Status: {p['status']}"),
            "url": p.get("url"),
        }


def fetch_usgs(start, end, min_mag):
    out = []
    while start < end:  # 30-day chunks keep each query under USGS's 20k-result cap
        stop = min(start + timedelta(days=30), end)
        url = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
               f"&starttime={start:%Y-%m-%dT%H:%M:%S}&endtime={stop:%Y-%m-%dT%H:%M:%S}&minmagnitude={min_mag}&{urlencode(BOX)}")
        out += parse_usgs(json.loads(get(url)))
        start = stop
    return out


# ---- NASA EONET ------------------------------------------------------------------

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
            (lng, lat), located = g["coordinates"][:2], "point"
        else:  # Polygon: average of the outer ring
            (lng, lat), located = centroid(g["coordinates"][0]), "area"
        t = datetime.fromisoformat(g["date"].replace("Z", "+00:00"))
        if source == "gdacs" and date_only(t, cat):
            t += timedelta(hours=5)  # EONET shifts GDACS's dates to US Eastern: 27 Dec 01:00 arrives as 26 Dec 20:00
        when, precision = timed(t, date_only(t, cat))
        mag = g.get("magnitudeValue")
        url = (ev.get("sources") or [{}])[0].get("url") or ev.get("link")
        if "navy.mil" in (url or ""):  # the storm warning centre takes its files down: NASA's own record stays
            url = ev.get("link")
        yield {
            "source": source, "source_id": sid, "category": cat, "event_time": when, "time_precision": precision,
            "time_kind": "observed", "lat": lat, "lng": lng, "located": located, "title": ev["title"],
            "severity": f"{mag:g} {g.get('magnitudeUnit') or ''}".strip() if mag is not None else None,
            "detail": join(ev.get("description"), f"{len(ev['geometry'])} observations" if len(ev["geometry"]) > 1 else None,
                           "Ongoing" if not ev.get("closed") else f"Closed {ev['closed'][:10]}"),
            "url": url,
        }


def fetch_eonet(start, end):
    url = f"https://eonet.gsfc.nasa.gov/api/v3/events?status=all&start={start:%Y-%m-%d}&end={end:%Y-%m-%d}"
    return list(parse_eonet(json.loads(get(url))))


# ---- GDACS -------------------------------------------------------------------------

# The SEARCH API (geteventlist) is often overloaded: 14-120 s per page, timeouts, 400s.
# These static RSS files are reliable. rss.xml = ongoing events, rss_7d.xml = last 7 days.
GDACS_FEEDS = ("https://www.gdacs.org/xml/rss.xml", "https://www.gdacs.org/xml/rss_7d.xml")
GDACS_NS = {"gdacs": "http://www.gdacs.org", "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#"}


def parse_gdacs_rss(xml):
    for it in ET.fromstring(xml).iter("item"):
        f = lambda path, it=it: it.findtext(path, namespaces=GDACS_NS)
        cat, lat, lng = GDACS_CATS.get(f("gdacs:eventtype")), f("geo:Point/geo:lat"), f("geo:Point/geo:long")
        if not cat or not lat or not lng or not f("gdacs:fromdate"):  # an item with no start date must not sink the feed
            continue
        start = parsedate_to_datetime(f("gdacs:fromdate"))
        when, precision = timed(start, date_only(start, cat))
        pop = f("gdacs:population")
        yield {
            "source": "gdacs", "source_id": f"{f('gdacs:eventtype')}{f('gdacs:eventid')}", "category": cat,
            "event_time": when, "time_precision": precision, "time_kind": "occurred",
            "reported_time": ts(parsedate_to_datetime(f("pubDate"))) if f("pubDate") else None,
            "lat": float(lat), "lng": float(lng), "title": (f("title") or "").rstrip(", "),
            "country": f("gdacs:country"), "severity": join(f"{f('gdacs:alertlevel')} alert", f("gdacs:severity")),
            "detail": join(strip_html(f("description")), pop and f"Population exposed: {pop}"),
            "url": f("link"),
        }


def fetch_gdacs():
    return each("gdacs", GDACS_FEEDS, lambda url: parse_gdacs_rss(get(url)))


# ---- NASA FIRMS ------------------------------------------------------------------

# Public keyless files. The area API needs a MAP_KEY. Only 24h / 48h / 7d windows exist.
FIRMS_URL = "https://firms.modaps.eosdis.nasa.gov/data/active_fire/modis-c6.1/csv/MODIS_C6_1_SouthEast_Asia_{}.csv"


def parse_firms(text, min_conf=80):
    for r in csv.DictReader(io.StringIO(text)):
        if int(r["confidence"]) < min_conf:  # low-confidence pixels are often sun glint or hot bare ground
            continue
        t = datetime.strptime(r["acq_date"] + r["acq_time"].zfill(4), "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
        yield {
            "source": "firms", "source_id": f"{r['satellite']}{r['acq_date']}{r['acq_time']}:{r['latitude']},{r['longitude']}",
            "category": "disaster.fire_hotspot", "event_time": ts(t), "time_kind": "detected",
            "lat": float(r["latitude"]), "lng": float(r["longitude"]), "title": "Satellite fire detection (MODIS)",
            "severity": f"{r['frp']} MW",
            "url": f"https://firms.modaps.eosdis.nasa.gov/map/#d:{r['acq_date']};@{r['longitude']},{r['latitude']},12.0z",
            "detail": join(f"{r['confidence']}% confidence", {"T": "Terra", "A": "Aqua"}.get(r["satellite"], r["satellite"]),
                           {"D": "daytime pass", "N": "night pass"}.get(r.get("daynight"))),
        }


def fetch_firms(days):
    window = "24h" if days <= 1 else "48h" if days <= 2 else "7d"
    return list(parse_firms(get(FIRMS_URL.format(window)).decode()))


# ---- Smithsonian GVP ---------------------------------------------------------------

GVP_FEED = "https://volcano.si.edu/news/WeeklyVolcanoRSS.xml"


def parse_gvp_rss(xml):
    for it in ET.fromstring(xml).iter("item"):
        point = it.findtext("{http://www.georss.org/georss}point")
        if not point:
            continue
        lat, lng = map(float, point.split())
        t = parsedate_to_datetime(it.findtext("pubDate"))
        guid = it.findtext("guid") or ""
        title = it.findtext("title") or ""
        yield {  # the guid names the volcano, not the week: add the date so each weekly report is its own row
            "source": "gvp", "source_id": f"{guid.rsplit('#', 1)[-1]}:{t:%Y-%m-%d}", "category": "disaster.volcano",
            "event_time": timed(t, True)[0], "time_precision": "week", "time_kind": "reported",
            "lat": lat, "lng": lng, "title": title, "place": title.split(" - ")[0],
            "severity": title.rsplit(" - ", 1)[-1] if title.count(" - ") >= 2 else None,  # "New Unrest", "Continuing Activity"
            "detail": strip_html(it.findtext("description"))[:600] or None, "url": guid or it.findtext("link"),
        }


# ---- alert wording -> category (CAP alerts name their event in words) ----------------

ALERT_STORM_WORDS = ("tornado", "thunderstorm", "typhoon", "tropical", "storm", "wind", "surge", "monsoon")


def alert_category(event):
    e = event.lower()
    if "flood" in e:
        return "disaster.flood"
    if "fire" in e:
        return "disaster.wildfire"
    return "disaster.storm" if any(w in e for w in ALERT_STORM_WORDS) else "disaster.other"


# ---- EMSC (European-Mediterranean Seismological Centre) ----------------------------

EMSC_URL = "https://www.seismicportal.eu/fdsnws/event/1/query?format=json&limit=20000&start={}&end={}&minmag={}&{}"


def parse_emsc(fc, usgs_rows=()):
    """EMSC quakes that USGS does not already have: EMSC republishes NEIC (= USGS) solutions, and its own
    solution of a quake USGS also located lands within ~2 min and ~1 degree of it."""
    usgs = [(datetime.fromisoformat(r["event_time"]).replace(tzinfo=timezone.utc), r["lat"], r["lng"]) for r in usgs_rows]
    for f in fc["features"]:
        p = f["properties"]
        if p.get("auth") == "NEIC":
            continue
        # to the second: Python 3.10 cannot read EMSC's one-digit fraction ("...:43.0Z")
        t = datetime.fromisoformat(p["time"][:19]).replace(tzinfo=timezone.utc)
        if any(abs((t - ut).total_seconds()) < 120 and abs(p["lat"] - la) < 1 and abs(p["lon"] - lo) < 1 for ut, la, lo in usgs):
            continue
        # EMSC writes "NEGROS- CEBU REG, PHILIPPINES"
        region = re.sub(r"\bReg\b", "Region", (p.get("flynn_region") or "Earthquake").title().replace("- ", "-"))
        mag = p.get("mag")
        yield {
            "source": "emsc", "source_id": p["unid"], "category": "disaster.earthquake", "event_time": ts(t),
            "time_kind": "occurred", "lat": p["lat"], "lng": p["lon"], "place": region,
            "title": f"M {mag} - {region}" if mag is not None else region,  # as USGS writes its own
            "severity": f"M{mag}" if mag is not None else None,
            "detail": join(f"Depth {p['depth']:.0f} km" if p.get("depth") is not None else None,
                           f"Located by {p['auth']}" if p.get("auth") else None),
            "url": f"https://www.seismicportal.eu/eventdetails.html?unid={p['unid']}",
        }


def fetch_emsc(start, end, min_mag):
    reply = get(EMSC_URL.format(f"{start:%Y-%m-%dT%H:%M:%S}", f"{end:%Y-%m-%dT%H:%M:%S}", min_mag, urlencode(BOX)))
    if not reply:  # no quakes in the window: EMSC answers 204 with an empty body, not an empty list
        return []
    return list(parse_emsc(json.loads(reply), fetch_usgs(start, end, min_mag)))


# ---- IFRC Alert Hub (official CAP warnings from national agencies, PAGASA's among them) -------

ALERTHUB_URL = "https://alerthub-api.ifrc.org/graphql/"
ALERTHUB_QUERY = """query ($offset: Int!) { public { alerts(pagination: {limit: 100, offset: $offset},
  filters: {infos: {severity: [SEVERE, EXTREME]}}) { count items { id sent url country { name iso3 } admin1s { bbox }
  infos { language event category severityDisplay certaintyDisplay headline description senderName expires
          areas { areaDesc polygons { value } circles { value } } } } } } }"""
ALERTHUB_CATS = {"FIRE": "disaster.wildfire", "GEO": "disaster.other", "MET": "disaster.storm"}


def cap_point(area, admin1s):
    """(lat, lng) of a CAP alert: its polygon's centre, its circle's centre, or its province's box. CAP writes 'lat,lon'."""
    for poly in area.get("polygons") or []:
        if pts := [tuple(map(float, p.split(","))) for p in (poly["value"] or "").split()]:
            return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    for circle in area.get("circles") or []:
        if value := (circle["value"] or "").split():
            lat, lng = value[0].split(",")
            return float(lat), float(lng)
    if len(admin1s) == 1 and admin1s[0].get("bbox"):  # one province: its box centre; a whole country is skipped
        ring = admin1s[0]["bbox"]["coordinates"][0] if isinstance(admin1s[0]["bbox"], dict) else None
        if ring:
            lng, lat = centroid(ring)
            return lat, lng
    return None


def english_first(infos):
    """A CAP alert carries one info block per language: prefer English, else the first."""
    return next((i for i in infos if (i.get("language") or "").lower().startswith("en")), infos[0] if infos else {})


def parse_alerthub(items):
    for a in items:
        info = english_first(a.get("infos") or ([a["info"]] if a.get("info") else []))
        areas = info.get("areas") or [{}]
        pt = cap_point(areas[0], a.get("admin1s") or [])
        if not pt:
            continue
        event = info.get("event") or ""
        cat = alert_category(event)
        if cat == "disaster.other":  # the event's words name no hazard: CAP's broad category says more
            cat = ALERTHUB_CATS.get(info.get("category"), cat)
        country = a.get("country") or {}
        yield {
            "source": "alerthub", "source_id": a["id"], "category": cat, "event_time": iso(a["sent"]), "time_kind": "issued",
            "lat": pt[0], "lng": pt[1], "located": "area", "title": info.get("headline") or event,
            "place": areas[0].get("areaDesc"), "country": country.get("name") or country.get("iso3"),
            "severity": join(event, info.get("severityDisplay"), info.get("certaintyDisplay")),
            "detail": join(f"Until {iso(info['expires'])} UTC" if info.get("expires") else None,
                           (info.get("description") or "").replace("\n", " ")[:600]),
            "actors": info.get("senderName"), "url": a.get("url"),
        }


def fetch_alerthub():
    rows, offset = [], 0
    while True:  # 100 per page; Severe + Extreme is a few hundred at a time
        body = json.dumps({"query": ALERTHUB_QUERY, "variables": {"offset": offset}}).encode()
        page = json.loads(get(ALERTHUB_URL, data=body, headers={"Content-Type": "application/json"}))["data"]["public"]["alerts"]
        rows += parse_alerthub(page["items"])
        offset += 100
        if offset >= page["count"] or not page["items"]:
            return rows
