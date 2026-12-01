"""Natural hazards in and around the Philippines: USGS and EMSC earthquakes, NASA EONET, GDACS, NASA FIRMS hotspots,
Smithsonian GVP volcanoes, and severe official warnings from the IFRC Alert Hub (PAGASA's among them)."""
import csv
import io
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlencode, urlparse

from region import LAT_BOX, LNG_BOX

from .common import centroid, get, iso, strip_html, timed, ts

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
    """True when a time is really just a date: midnight on the dot, or a wildfire on the hour (GDACS wildfires
    all arrive as 19:00). Storm advisories at 06:00 or 12:00 are real times and stay exact."""
    on_hour = dt.minute == 0 and dt.second == 0
    return on_hour and (dt.hour == 0 or category == "disaster.wildfire")


def join(*parts):
    return " · ".join(p for p in parts if p) or None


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
        when, precision = timed(t, date_only(t, cat))
        mag = g.get("magnitudeValue")
        yield {
            "source": source, "source_id": sid, "category": cat, "event_time": when, "time_precision": precision,
            "time_kind": "observed", "lat": lat, "lng": lng, "located": located, "title": ev["title"],
            "severity": f"{mag:g} {g.get('magnitudeUnit') or ''}".strip() if mag is not None else None,
            "detail": join(ev.get("description"), f"{len(ev['geometry'])} observations" if len(ev["geometry"]) > 1 else None,
                           "Ongoing" if not ev.get("closed") else f"Closed {ev['closed'][:10]}"),
            "url": (ev.get("sources") or [{}])[0].get("url") or ev.get("link"),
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
        f = lambda path: it.findtext(path, namespaces=GDACS_NS)
        cat, lat, lng = GDACS_CATS.get(f("gdacs:eventtype")), f("geo:Point/geo:lat"), f("geo:Point/geo:long")
        if not cat or not lat or not lng:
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
            "severity": f"{r['frp']} MW", "url": "https://firms.modaps.eosdis.nasa.gov/map/",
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
<<<<<<< HEAD
    return "disaster.storm" if any(w in e for w in NWS_STORM_WORDS) else "disaster.other"


def parse_nws(fc):
    for f in fc["features"]:
        g, p = f["geometry"], f["properties"]
        # shortcut: zone-only alerts (most watches/advisories) have no shape; each zone needs its own request.
        if not g:
            continue
        lng, lat = centroid(g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0])
        until = p.get("ends") or p.get("expires")
        yield {
            "source": "nws", "source_id": p["id"], "category": nws_category(p["event"]),
            "event_time": iso(p["sent"]), "time_kind": "issued", "lat": lat, "lng": lng, "located": "area",
            "title": p.get("headline") or p["event"], "place": p.get("areaDesc"), "country": "United States",
            "severity": join(p["event"], p.get("severity"), p.get("certainty")),
            "detail": join(f"Until {iso(until)} UTC" if until else None,
                           (p.get("description") or "").replace("\n", " ")[:600]),
            "actors": p.get("senderName"), "url": f.get("id"),
        }
=======
    return "disaster.storm" if any(w in e for w in ALERT_STORM_WORDS) else "disaster.other"
>>>>>>> c5415a7017457ce62640f238e928f7d860cb2249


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
        t = datetime.fromisoformat(p["time"].replace("Z", "+00:00"))
        if any(abs((t - ut).total_seconds()) < 120 and abs(p["lat"] - la) < 1 and abs(p["lon"] - lo) < 1 for ut, la, lo in usgs):
            continue
        region = (p.get("flynn_region") or "Earthquake").title()
        yield {
            "source": "emsc", "source_id": p["unid"], "category": "disaster.earthquake", "event_time": ts(t),
            "time_kind": "occurred", "lat": p["lat"], "lng": p["lon"], "title": region, "place": region,
            "severity": f"M{p['mag']}" if p.get("mag") is not None else None,
            "detail": join(f"Depth {p['depth']:.0f} km" if p.get("depth") is not None else None,
                           f"Located by {p['auth']}" if p.get("auth") else None),
            "url": f"https://www.seismicportal.eu/eventdetails.html?unid={p['unid']}",
        }


def fetch_emsc(start, end, min_mag):
    fc = json.loads(get(EMSC_URL.format(f"{start:%Y-%m-%dT%H:%M:%S}", f"{end:%Y-%m-%dT%H:%M:%S}", min_mag, urlencode(BOX))))
    return list(parse_emsc(fc, fetch_usgs(start, end, min_mag)))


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
        pts = [tuple(map(float, p.split(","))) for p in poly["value"].split()]
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    for circle in area.get("circles") or []:
        lat, lng = circle["value"].split()[0].split(",")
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
        cat = alert_category(event) if alert_category(event) != "disaster.other" else ALERTHUB_CATS.get(info.get("category"), "disaster.other")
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
