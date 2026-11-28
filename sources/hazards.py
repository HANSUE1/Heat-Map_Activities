"""Natural hazards: USGS earthquakes, NASA EONET, GDACS, NASA FIRMS hotspots, Smithsonian GVP volcanoes, NWS alerts."""
import csv
import io
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urlparse

from .common import centroid, get, iso, ts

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
