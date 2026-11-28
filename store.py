"""SQLite event store: schema, shared category taxonomy, filter parsing and heatmap queries."""
import os
import sqlite3
from datetime import date, datetime, timedelta, timezone

DB_PATH = os.environ.get("HEATMAP_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "events.db"))

# Unified taxonomy shown in the filter UI. Every source maps into these ids.
CATEGORIES = {
    "disaster.earthquake": "Earthquake",
    "disaster.wildfire": "Wildfire",
    "disaster.fire_hotspot": "Fire hotspot (satellite)",
    "disaster.storm": "Severe storm / cyclone",
    "disaster.flood": "Flood",
    "disaster.volcano": "Volcano",
    "disaster.drought": "Drought",
    "disaster.other": "Other natural event",
    "civil.protest": "Protest (news)",
    # crime.* comes from city police portals and from GDELT news; the popup names the source
    "crime.homicide": "Homicide / killing",
    "crime.violent": "Assault / violence",
    "crime.sexual": "Sexual assault",
    "crime.kidnapping": "Kidnapping / trafficking",
    "crime.robbery": "Robbery",
    "crime.burglary": "Burglary",
    "crime.theft": "Theft",
    "crime.vehicle_theft": "Vehicle theft",
    "crime.fraud": "Fraud / forgery",
    "crime.vandalism": "Vandalism / arson",
    "crime.drugs": "Drugs",
    "crime.weapons": "Weapons offense",
    "crime.other": "Other crime",
    "crime.bombing": "Bombing / attack (news)",
    "crime.arrest": "Arrest / detention (news)",
    "conflict.armed": "Armed clashes (news)",
    "conflict.mass_violence": "Mass violence (news)",
    # social.* = public posts (Mastodon, Bluesky, Reddit, Telegram) found by keyword and placed by place name
    "social.disaster": "Disaster posts",
    "social.unrest": "Protest / conflict posts",
    "social.crime": "Crime / violence posts",
    # headline.* = news site headlines (Google News search, outlet RSS feeds), placed by the city they name
    "headline.disaster": "Disaster headlines",
    "headline.unrest": "Protest / conflict headlines",
    "headline.crime": "Crime / violence headlines",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    source     TEXT NOT NULL,
    source_id  TEXT NOT NULL,
    category   TEXT NOT NULL,
    event_time TEXT NOT NULL,  -- UTC, 'YYYY-MM-DD HH:MM:SS', compared as text
    lat        REAL NOT NULL,
    lng        REAL NOT NULL,
    title      TEXT,
    detail     TEXT,
    url        TEXT,
    PRIMARY KEY (source, source_id)
);
CREATE INDEX IF NOT EXISTS events_cat_time ON events (category, event_time);
CREATE INDEX IF NOT EXISTS events_time ON events (event_time);  -- MIN/MAX and newest-first without a full scan
-- history months already fetched per source ('2005-01'), so a backfill never downloads a month twice
CREATE TABLE IF NOT EXISTS coverage (source TEXT NOT NULL, month TEXT NOT NULL, PRIMARY KEY (source, month));
"""


def connect(path=None):
    con = sqlite3.connect(path or DB_PATH, timeout=30)
    # WAL: the map server keeps reading while `ingest.py --every` writes, instead of failing with "database is locked"
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def upsert(con, rows):
    """rows: dicts with the table's columns. Re-ingesting the same source event replaces it."""
    con.executemany(
        "INSERT OR REPLACE INTO events VALUES "
        "(:source, :source_id, :category, :event_time, :lat, :lng, :title, :detail, :url)",
        rows,
    )
    con.commit()
    return len(rows)


def covered(con):
    return set(con.execute("SELECT source, month FROM coverage"))


def mark_covered(con, source, month):
    con.execute("INSERT OR IGNORE INTO coverage VALUES (?, ?)", (source, month))
    con.commit()


def newest(con, source):
    """Latest stored event_time of one source, or None."""
    return con.execute("SELECT MAX(event_time) FROM events WHERE source = ?", (source,)).fetchone()[0]


def parse_filters(qs):
    """Validate query-string params (dict of lists, from urllib.parse.parse_qs). Raises ValueError."""
    def one(name, default=None):
        return qs.get(name, [default])[0]

    end = date.fromisoformat(one("end", datetime.now(timezone.utc).date().isoformat()))  # events are stored in UTC
    start = date.fromisoformat(one("start", (end - timedelta(days=7)).isoformat()))
    if start > end:
        raise ValueError("start after end")
    cats = [c for c in one("categories", "").split(",") if c] or list(CATEGORIES)
    bad = [c for c in cats if c not in CATEGORIES]
    if bad:
        raise ValueError(f"unknown categories: {bad}")
    # bbox = west,south,east,north. Leaflet can report longitudes past +-180 when the world wraps.
    # shortcut: clamps to one world copy, so a view straddling the antimeridian shows one side only.
    w, s, e, n = (float(v) for v in one("bbox", "-180,-90,180,90").split(","))
    bbox = (max(w, -180.0), max(s, -90.0), min(e, 180.0), min(n, 90.0))
    zoom = min(max(int(one("zoom", "2")), 0), 20)
    return {"start": start, "end": end, "cats": cats, "bbox": bbox, "zoom": zoom}


def _where(f):
    w, s, e, n = f["bbox"]
    sql = (
        f"category IN ({','.join('?' * len(f['cats']))}) "
        "AND event_time >= ? AND event_time < ? "
        "AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?"
    )
    args = [*f["cats"], f["start"].isoformat(), (f["end"] + timedelta(days=1)).isoformat(), s, n, w, e]
    return sql, args


def heatmap(con, f):
    """Server-side grid aggregation: [[lat, lng, count], ...] with cells ~16px wide at the given zoom.
    Cells near the heat radius keep blobs from piling up: at 4px, ~200 overlapped per pixel and everything saturated."""
    cell = 360 / 2 ** f["zoom"] / 16
    sql, args = _where(f)
    rows = con.execute(
        f"SELECT ROUND(lat / ?) * ?, ROUND(lng / ?) * ?, COUNT(*) FROM events WHERE {sql} GROUP BY 1, 2",
        [cell, cell, cell, cell, *args],
    ).fetchall()
    return [list(r) for r in rows]


def events(con, f, limit=1000):
    """Raw points for high zoom, newest first."""
    sql, args = _where(f)
    cur = con.execute(
        f"SELECT category, event_time, lat, lng, title, detail, url, source FROM events "
        f"WHERE {sql} ORDER BY event_time DESC LIMIT ?",
        [*args, limit],
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur]


def meta(con, f=None):
    """Categories with counts (within f's date range when given, else all stored), plus first/last event time."""
    where, args = "", []
    if f:
        where, args = "WHERE event_time >= ? AND event_time < ?", [f["start"].isoformat(), (f["end"] + timedelta(days=1)).isoformat()]
    counts = dict(con.execute(f"SELECT category, COUNT(*) FROM events {where} GROUP BY 1", args))
    first, last = con.execute("SELECT MIN(event_time), MAX(event_time) FROM events").fetchone()
    return {
        "categories": [{"id": k, "label": v, "count": counts.get(k, 0)} for k, v in CATEGORIES.items()],
        "first": first,
        "last": last,
    }
