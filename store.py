"""SQLite event store: schema, shared category taxonomy, filter parsing and heatmap queries."""
import os
import sqlite3
import time as time_module  # `time` is the datetime class here
from datetime import date, datetime, time, timedelta, timezone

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
    # social.* = public posts (Mastodon, Bluesky, Reddit, Telegram, Facebook, Instagram) found by keyword and placed by place name
    "social.disaster": "Disaster posts",
    "social.unrest": "Protest / conflict posts",
    "social.crime": "Crime / violence posts",
    # headline.* = news site headlines (Google News search, outlet RSS feeds), placed by the city they name
    "headline.disaster": "Disaster headlines",
    "headline.unrest": "Protest / conflict headlines",
    "headline.crime": "Crime / violence headlines",
    "headline.other": "Other news",  # every other headline that names a place: politics, business, sport...
}

SCHEMA_VERSION = 2
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    source         TEXT NOT NULL,
    source_id      TEXT NOT NULL,
    category       TEXT NOT NULL,
    event_time     TEXT NOT NULL,  -- UTC 'YYYY-MM-DD HH:MM:SS', compared as text. The time the map filters on.
    time_kind      TEXT NOT NULL,  -- what event_time is: occurred, observed, detected, issued, reported, published, posted
    time_precision TEXT NOT NULL,  -- exact, day or week. Day and week times are stored at 12:00 UTC.
    reported_time  TEXT,           -- UTC, when the source published it, if that differs
    lat            REAL NOT NULL,
    lng            REAL NOT NULL,
    located        TEXT NOT NULL,  -- point (the source's coordinates), area (centre of a region), name (a city named in the text)
    title          TEXT,
    detail         TEXT,           -- the source's own description or summary
    place          TEXT,
    country        TEXT,
    severity       TEXT,           -- magnitude, alert level, intensity...
    deaths         INTEGER,
    actors         TEXT,           -- who was involved, when the source says
    url            TEXT,
    PRIMARY KEY (source, source_id)
);
CREATE INDEX IF NOT EXISTS events_cat_time ON events (category, event_time);
CREATE INDEX IF NOT EXISTS events_time ON events (event_time);  -- MIN/MAX and newest-first without a full scan
-- history months already fetched per source ('2005-01'), so a backfill never downloads a month twice
CREATE TABLE IF NOT EXISTS coverage (source TEXT NOT NULL, month TEXT NOT NULL, PRIMARY KEY (source, month));
"""
COLUMNS = ("source", "source_id", "category", "event_time", "time_kind", "time_precision", "reported_time", "lat", "lng",
           "located", "title", "detail", "place", "country", "severity", "deaths", "actors", "url")
DEFAULTS = {c: None for c in COLUMNS} | {"time_kind": "occurred", "time_precision": "exact", "located": "point"}


def _migrate(con):
    """v1 (one time field, title/detail only) -> v2. The old rows are kept as events_v1 and the data is collected
    again in the new shape: history months are forgotten so they are fetched anew.
    The server opens several connections at once, so the check and the upgrade run under one write lock: a second
    connection waits, then sees the new version. (Without it, two upgrades in a row emptied the backup.)"""
    if con.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
        return
    if con.in_transaction:
        con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        if con.execute("PRAGMA user_version").fetchone()[0] < SCHEMA_VERSION:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "events" in tables and "time_kind" not in {r[1] for r in con.execute("PRAGMA table_info(events)")}:
                backup = next(n for n in ("events_v1", *(f"events_v1_{i}" for i in range(2, 99))) if n not in tables)
                for stmt in ("DROP INDEX IF EXISTS events_cat_time", "DROP INDEX IF EXISTS events_time",
                             f"ALTER TABLE events RENAME TO {backup}", "DROP TABLE IF EXISTS coverage"):
                    con.execute(stmt)
            for stmt in SCHEMA.split(";"):
                if stmt.strip():
                    con.execute(stmt)
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    except BaseException:
        con.rollback()
        raise


def connect(path=None):
    con = sqlite3.connect(path or DB_PATH, timeout=30)
    try:
        # WAL: the map server keeps reading while the collector writes, instead of failing with "database is locked".
        # Switching to it needs the file to itself and SQLite does not wait for that, so retry briefly (first start only).
        for attempt in range(100):
            try:
                con.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError:
                if attempt == 99:
                    raise
                time_module.sleep(0.05)
        if con.in_transaction:
            con.commit()
        _migrate(con)
        con.executescript(SCHEMA)  # no-op once the tables exist
        return con
    except BaseException:
        con.close()
        raise


def upsert(con, rows):
    """rows: dicts with any of COLUMNS (source, source_id, category, event_time, lat, lng required).
    Re-ingesting the same source event replaces it."""
    con.executemany(f"INSERT OR REPLACE INTO events ({', '.join(COLUMNS)}) VALUES ({', '.join(':' + c for c in COLUMNS)})",
                    [DEFAULTS | r for r in rows])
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
    """Validate query-string params (dict of lists, from urllib.parse.parse_qs). Raises ValueError.
    start and end are days in the viewer's time zone; tz is its offset as JavaScript gives it (minutes, UTC - local)."""
    def one(name, default=None):
        return qs.get(name, [default])[0]

    tz = int(one("tz", "0"))
    if abs(tz) > 14 * 60:
        raise ValueError("tz out of range")
    local_today = (datetime.now(timezone.utc) - timedelta(minutes=tz)).date()
    end = date.fromisoformat(one("end", local_today.isoformat()))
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
    return {"start": start, "end": end, "tz": tz, "cats": cats, "bbox": bbox, "zoom": zoom}


def utc_bounds(f):
    """The viewer's local days [start 00:00, end+1 00:00) as UTC store times."""
    def at(d):
        return (datetime.combine(d, time()) + timedelta(minutes=f["tz"])).strftime("%Y-%m-%d %H:%M:%S")
    return at(f["start"]), at(f["end"] + timedelta(days=1))


def _where(f):
    w, s, e, n = f["bbox"]
    sql = (
        f"category IN ({','.join('?' * len(f['cats']))}) "
        "AND event_time >= ? AND event_time < ? "
        "AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?"
    )
    return sql, [*f["cats"], *utc_bounds(f), s, n, w, e]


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
    """Raw events for the list and the dots, newest first, with every field."""
    sql, args = _where(f)
    cur = con.execute(f"SELECT {', '.join(COLUMNS)} FROM events WHERE {sql} ORDER BY event_time DESC LIMIT ?", [*args, limit])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur]


def meta(con, f=None):
    """Categories with counts (within f's date range when given, else all stored), plus first/last event time."""
    where, args = "", []
    if f:
        where, args = "WHERE event_time >= ? AND event_time < ?", list(utc_bounds(f))
    counts = dict(con.execute(f"SELECT category, COUNT(*) FROM events {where} GROUP BY 1", args))
    first, last = con.execute("SELECT MIN(event_time), MAX(event_time) FROM events").fetchone()
    return {
        "categories": [{"id": k, "label": v, "count": counts.get(k, 0)} for k, v in CATEGORIES.items()],
        "first": first,
        "last": last,
    }
