"""Pull events from USGS, NASA EONET, GDACS and GDELT into the local store.

Idempotent: re-running replaces events it has seen. Schedule it every 15-60 min
(Windows Task Scheduler / cron), e.g.  python ingest.py --days 2 --gdelt-hours 1
"""
import argparse
import csv
import io
import json
import ssl
import sys
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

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
# CAMEO root event codes in GDELT
GDELT_CATS = {
    "14": "civil.protest",
    "18": "crime.violent",
    "19": "conflict.armed",
    "20": "conflict.mass_violence",
}


def get(url, tries=3):
    for i in range(tries):
        try:  # GDACS is slow and sometimes stalls; a retry usually goes through
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90, context=TLS) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            # GDACS reports its own DB-pool timeouts as 400; 404 (missing GDELT slot) is final
            if e.code not in (400, 429, 500, 502, 503, 504) or i == tries - 1:
                raise
        except (TimeoutError, ConnectionError):
            if i == tries - 1:
                raise


def ts(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def iso(s):
    """'2026-11-23T19:00:00Z' or '2026-11-23T19:00:00' (GDACS, UTC) -> store format."""
    return ts(datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=timezone.utc))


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
        if any(s["id"] == "GDACS" for s in ev.get("sources", [])):
            continue  # same event arrives from GDACS directly
        if not ev.get("geometry"):
            continue
        g = ev["geometry"][-1]  # latest position, so a storm track counts once
        if g["type"] == "Point":
            lng, lat = g["coordinates"][:2]
        else:  # Polygon: average of the outer ring
            ring = g["coordinates"][0]
            lng, lat = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
        mag = g.get("magnitudeValue")
        yield {
            "source": "eonet", "source_id": ev["id"], "category": cat, "event_time": iso(g["date"]),
            "lat": lat, "lng": lng, "title": ev["title"],
            "detail": f"{mag} {g.get('magnitudeUnit') or ''}".strip() if mag is not None else None,
            "url": (ev.get("sources") or [{}])[0].get("url") or ev.get("link"),
        }


def fetch_eonet(start, end):
    url = f"https://eonet.gsfc.nasa.gov/api/v3/events?status=all&start={start:%Y-%m-%d}&end={end:%Y-%m-%d}"
    return list(parse_eonet(json.loads(get(url))))


# ---- GDACS ------------------------------------------------------------------

def parse_gdacs(fc):
    for f in fc["features"]:
        p = f["properties"]
        cat = GDACS_CATS.get(p["eventtype"])
        if not cat or f["geometry"]["type"] != "Point":
            continue
        lng, lat = f["geometry"]["coordinates"][:2]
        yield {
            "source": "gdacs", "source_id": f"{p['eventtype']}{p['eventid']}", "category": cat,
            "event_time": iso(p["fromdate"]), "lat": lat, "lng": lng, "title": p.get("name"),
            "detail": f"{p.get('alertlevel')} alert", "url": (p.get("url") or {}).get("report"),
        }


def fetch_gdacs(start, end):
    base = ("https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
            f"?fromdate={start:%Y-%m-%d}&todate={end:%Y-%m-%d}"
            f"&eventlist={';'.join(GDACS_CATS)}&alertlevel=green;orange;red")
    out = []
    for page in range(1, 51):  # 100 per page; GDACS answers past the last page with an empty body
        body = get(f"{base}&pagenumber={page}")
        feats = json.loads(body)["features"] if body.strip() else []
        if not feats:
            break
        out += parse_gdacs({"features": feats})
    return out


# ---- GDELT 2.0 events (news) -----------------------------------------------

def parse_gdelt_row(r):
    """One tab-separated row of a GDELT 2.0 export file (61 columns)."""
    cat = GDELT_CATS.get(r[28])
    # ActionGeo_Type 0 = none, 1 = country centroid: drop, they pile into fake national hotspots.
    if not cat or r[51] in ("0", "1") or not r[56] or not r[57]:
        return None
    return {
        "source": "gdelt", "source_id": r[0], "category": cat,
        "event_time": ts(datetime.strptime(r[59], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)),
        "lat": float(r[56]), "lng": float(r[57]), "title": r[52], "detail": f"CAMEO {r[26]}", "url": r[60],
    }


def _gdelt_file(stamp):
    try:
        data = get(f"https://data.gdeltproject.org/gdeltv2/{stamp}.export.CSV.zip")
    except urllib.error.HTTPError:
        return []  # GDELT occasionally skips a 15-min slot
    z = zipfile.ZipFile(io.BytesIO(data))
    text = io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8", errors="replace")
    rows = (parse_gdelt_row(r) for r in csv.reader(text, delimiter="\t") if len(r) >= 61)
    return [r for r in rows if r]


def fetch_gdelt(hours):
    latest = get("https://data.gdeltproject.org/gdeltv2/lastupdate.txt").split()[2].decode()
    t = datetime.strptime(latest.rsplit("/", 1)[1][:14], "%Y%m%d%H%M%S")
    stamps = [(t - timedelta(minutes=15 * i)).strftime("%Y%m%d%H%M%S") for i in range(hours * 4)]
    with ThreadPoolExecutor(8) as pool:
        return [row for rows in pool.map(_gdelt_file, stamps) for row in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="window for USGS / EONET / GDACS (default 30)")
    ap.add_argument("--gdelt-hours", type=int, default=24, help="GDELT news backfill, 4 files per hour (default 24)")
    ap.add_argument("--min-mag", type=float, default=2.5, help="USGS minimum magnitude (default 2.5)")
    a = ap.parse_args()

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=a.days)
    jobs = {
        "usgs": lambda: fetch_usgs(start, end, a.min_mag),
        "eonet": lambda: fetch_eonet(start, end),
        "gdacs": lambda: fetch_gdacs(start, end),
        "gdelt": lambda: fetch_gdelt(a.gdelt_hours),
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
