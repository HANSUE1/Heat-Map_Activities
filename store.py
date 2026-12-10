"""SQLite event store: schema, shared category taxonomy, filter parsing and heatmap queries."""
import os
import re
import sqlite3
import statistics
import time as time_module  # `time` is the datetime class here
from datetime import date, datetime, time, timedelta, timezone

from sources.keywords import NEWS_WORDS, word_category
from sources.news import DATELINE, NATIONAL_DESKS, SOCIAL_OUTLETS, place_of, unplaced
from sources.places import PLACE_STOP
from sources.social import philippine, social_row

DB_PATH = os.environ.get("HEATMAP_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "events.db"))

# Every report is classified twice: what happened (topic.subtype, below) and how we know (evidence, from its source).
# Topic -> label, in display order. A category id starts with its topic.
TOPICS = {
    "disaster": "Natural hazards",
    "conflict": "Conflict & security",
    "unrest": "Civil unrest",
    "crime": "Crime & policing",
    "health": "Public health",
    "politics": "Elections",
    "mobility": "Traffic & mobility",
    "news": "General news",
}
CATEGORIES = {
    "disaster.earthquake": "Earthquake",
    "disaster.wildfire": "Wildfire",
    "disaster.fire_hotspot": "Fire hotspot (satellite)",
    "disaster.storm": "Severe storm / cyclone",
    "disaster.flood": "Flood",
    "disaster.volcano": "Volcano",
    "disaster.drought": "Drought",
    "disaster.other": "Other hazard",
    "conflict.armed": "Armed clashes",
    "conflict.mass_violence": "Mass violence",
    "conflict.bombing": "Bombing / explosion",
    "unrest.protest": "Protest",
    "unrest.riot": "Riot",
    "crime.homicide": "Homicide / killing",
    "crime.violent": "Assault / violence",
    "crime.sexual": "Sexual assault",
    "crime.kidnapping": "Kidnapping / trafficking",
    "crime.robbery": "Robbery",
    "crime.arrest": "Arrest / detention",
    "health.disease": "Disease / outbreak",
    "politics.election": "Elections / vote-buying",
    "mobility.traffic": "Traffic / road closure",
    "mobility.crash": "Road crash",
    "mobility.strike": "Transport strike",
    "news.other": "Other news",  # headlines with no crisis word that name a place: politics, business, sport...
}

# Evidence, most to least reliable -> label. Set from the source on every upsert (evidence_of), never by the source module.
EVIDENCE = {
    "official": "Official & measured",  # agencies, sensors, ACLED's curated events
    "headline": "News headline",        # Google News and outlet feeds, filed by a word in the headline
    "coded": "Machine-coded news",      # GDELT: events a program read out of news articles
    "social": "Social post",            # public posts, filed by a word in the post
}
SOCIAL_SOURCES = ("mastodon", "bluesky", "reddit", "telegram", "facebook", "instagram")


def evidence_of(source):
    if source == "gdelt":
        return "coded"
    if source.startswith(("google-news", "rss-")):  # google-news-search: rows of the old search adapter
        return "headline"
    return "social" if source in SOCIAL_SOURCES else "official"


SCHEMA_VERSION = 9
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    source         TEXT NOT NULL,
    source_id      TEXT NOT NULL,
    category       TEXT NOT NULL,  -- topic.subtype, one of CATEGORIES
    evidence       TEXT NOT NULL DEFAULT 'official',  -- one of EVIDENCE, from the source (evidence_of)
    event_time     TEXT NOT NULL,  -- UTC 'YYYY-MM-DD HH:MM:SS', compared as text. The time the map filters on.
    time_kind      TEXT NOT NULL,  -- what event_time is: occurred, observed, detected, issued, reported, published, posted
    time_precision TEXT NOT NULL,  -- exact, day or week. Day and week times are stored at 12:00 UTC.
    reported_time  TEXT,           -- UTC, when the source published it, if that differs
    lat            REAL NOT NULL,
    lng            REAL NOT NULL,
    located        TEXT NOT NULL,  -- point (the source's coordinates), area (centre of a region or named province), name (a
                                   -- city named in the text), outlet (a regional paper's home city: the text names no place),
                                   -- country (nationwide: national news naming no place, kept off the heat and the bbox)
    title          TEXT,
    detail         TEXT,           -- the source's own description or summary
    place          TEXT,
    country        TEXT,
    severity       TEXT,           -- magnitude, alert level, intensity...
    deaths         INTEGER,
    actors         TEXT,           -- who was involved, when the source says
    url            TEXT,
    seen_at        TEXT,           -- UTC, when this store first got it (to the microsecond), NULL for rows stored before v4
    story          INTEGER,        -- rowid of the first report of the same story (_group): one event, however many outlets
    PRIMARY KEY (source, source_id)
);
CREATE INDEX IF NOT EXISTS events_cat_ev_time ON events (category, evidence, event_time);
CREATE INDEX IF NOT EXISTS events_time ON events (event_time);  -- MIN/MAX and newest-first without a full scan
CREATE INDEX IF NOT EXISTS events_seen ON events (seen_at);  -- the rows one pull added, for its delay
CREATE INDEX IF NOT EXISTS events_story ON events (story);  -- how many sources carry each listed report
-- history months already fetched per source ('2005-01'), so a backfill never downloads a month twice
CREATE TABLE IF NOT EXISTS coverage (source TEXT NOT NULL, month TEXT NOT NULL, PRIMARY KEY (source, month));
"""
COLUMNS = ("source", "source_id", "category", "evidence", "event_time", "time_kind", "time_precision", "reported_time", "lat", "lng",
           "located", "title", "detail", "place", "country", "severity", "deaths", "actors", "url")
DEFAULTS = {c: None for c in COLUMNS} | {"time_kind": "occurred", "time_precision": "exact", "located": "point"}


def _migrate(con):
    """v1 (one time field, title/detail only) -> v2. The old rows are kept as events_v1 and the data is collected
    again in the new shape: history months are forgotten so they are fetched anew.
    v2 -> v3: adds the evidence column and moves categories to topic.subtype, in place (_refile); nothing is fetched again.
    v3 -> v4: adds seen_at, in place; older rows keep NULL (their arrival time is unknown).
    v4 -> v5: adds story and groups the stored rows (_group); headlines placed by a national desk's dateline are placed
    again without it, and dropped if they name no other place (_replace), as a pull now does.
    v5 -> v6: the search adapter's headlines were filed official, so never grouped: _refile files and regroups them.
    v7 -> v8: rows on names now in PLACE_STOP are placed again, Google News reposts of social posts go (_replace_names).
    v8 -> v9: headlines on Manila are placed again on the district they name (places.DISTRICTS); all-capitals posts
    naming a foreign city go (_replace_names).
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
            cols = {r[1] for r in con.execute("PRAGMA table_info(events)")}
            if "events" in tables and "time_kind" not in cols:
                backup = next(n for n in ("events_v1", *(f"events_v1_{i}" for i in range(2, 99))) if n not in tables)
                for stmt in ("DROP INDEX IF EXISTS events_cat_time", "DROP INDEX IF EXISTS events_time",
                             f"ALTER TABLE events RENAME TO {backup}", "DROP TABLE IF EXISTS coverage"):
                    con.execute(stmt)
            elif "events" in tables and "evidence" not in cols:  # v2: the new index below needs the column first
                con.execute("ALTER TABLE events ADD COLUMN evidence TEXT NOT NULL DEFAULT 'official'")
                con.execute("DROP INDEX IF EXISTS events_cat_time")
            if "events" in tables and "time_kind" in cols and "seen_at" not in cols:  # v2 or v3; v1 was renamed above
                con.execute("ALTER TABLE events ADD COLUMN seen_at TEXT")
            if "events" in tables and "time_kind" in cols and "story" not in cols:
                con.execute("ALTER TABLE events ADD COLUMN story INTEGER")
            for stmt in SCHEMA.split(";"):
                if stmt.strip():
                    con.execute(stmt)
            _refile(con)
            if {"located", "place", "detail"} <= cols:
                _replace(con)
                _drop_foreign_posts(con)
                _replace_names(con)
            _group(con)
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    except BaseException:
        con.rollback()
        raise


def _refile(con):
    """v2 -> v3 categories: evidence from the source, then topic.subtype ids. Headlines and posts were filed by kind only
    (headline.crime); they are filed again by the word in their own text. Safe to run twice."""
    con.create_function("evidence_of", 1, evidence_of, deterministic=True)
    # a row filed official by mistake was never grouped (official rows are their own story): _group gives it one
    con.execute("UPDATE events SET story = NULL WHERE evidence = 'official' AND evidence_of(source) != 'official'")
    con.execute("UPDATE events SET evidence = evidence_of(source)")
    for old, new in (("civil.protest", "unrest.protest"), ("crime.bombing", "conflict.bombing"), ("headline.other", "news.other")):
        con.execute("UPDATE events SET category = ? WHERE category = ?", (new, old))
    con.execute("UPDATE events SET category = 'unrest.riot' WHERE category = 'unrest.protest' AND "
                "((source = 'gdelt' AND detail LIKE 'Coded as: Violent protest or riot%') OR "
                "(source = 'acled' AND severity IN ('Violent demonstration', 'Mob violence')))")
    fallback = {"disaster": "disaster.other", "unrest": "unrest.protest", "crime": "crime.violent"}
    rows = con.execute("SELECT rowid, category, title, detail FROM events "
                       "WHERE category LIKE 'headline.%' OR category LIKE 'social.%'").fetchall()
    con.executemany("UPDATE events SET category = ? WHERE rowid = ?",
                    [(word_category(f"{t or ''} {d or ''}", NEWS_WORDS) or fallback.get(c.split(".")[1], "news.other"), i)
                     for i, c, t, d in rows])


def _replace(con):
    """v4 -> v5: headlines put on Manila by "MANILA, Philippines —" are placed again by place_of, or dropped."""
    rows = con.execute("SELECT rowid, title, detail FROM events WHERE evidence = 'headline' AND located = 'name' "
                       "AND place = 'Manila'").fetchall()
    for rowid, title, detail in rows:
        m = DATELINE.match(detail or "")
        if not (m and m[1] in NATIONAL_DESKS):
            continue
        loc = place_of(title, detail)
        if loc:
            con.execute("UPDATE events SET lat = ?, lng = ?, located = ?, place = ? WHERE rowid = ?", (*loc, rowid))
        else:
            con.execute("DELETE FROM events WHERE rowid = ?", (rowid,))


def _drop_foreign_posts(con):
    """v6 -> v7: posts placed on a Philippine town that only shares a foreign place's name are dropped (social.philippine)."""
    rows = con.execute("SELECT rowid, place, title, detail FROM events WHERE evidence = 'social' AND located = 'name'").fetchall()
    con.executemany("DELETE FROM events WHERE rowid = ?",
                    [(i,) for i, place, t, d in rows if not philippine(f"{d or t or ''}", place or "")])



def _replace_names(con):
    """v7 -> v8, as a pull now files them: headlines placed on a name now in PLACE_STOP ("Curry", "Villanueva") are
    placed again, put on the Nationwide shelf or dropped; Google News' reposts of Facebook or YouTube posts are dropped;
    posts are checked again (social.philippine now lets a foreign place outweigh a Philippine name)."""
    con.execute(f"DELETE FROM events WHERE source = 'google-news' AND actors IN ({','.join('?' * len(SOCIAL_OUTLETS))})",
                tuple(SOCIAL_OUTLETS))
    rows = con.execute("SELECT rowid, source, url, title, detail, place FROM events WHERE evidence = 'headline' "
                       "AND located = 'name'").fetchall()
    for rowid, source, url, title, detail, place in rows:
        if (place or "").lower() not in PLACE_STOP and place != "Manila":  # Manila: its district, if one is named
            continue
        loc = place_of(title or "", detail or "") or unplaced(source, url, title or "", detail or "")
        if loc:
            con.execute("UPDATE events SET lat = ?, lng = ?, located = ?, place = ? WHERE rowid = ?", (*loc, rowid))
        else:
            con.execute("DELETE FROM events WHERE rowid = ?", (rowid,))
    _drop_foreign_posts(con)


def replace_all(con):
    """Every report placed from its own words (headlines, posts) is placed again with today's rules, so a fix to the
    gazetteer or the filters reaches the stored reports too: server.py runs it at each start. One that names no place
    goes on the Nationwide shelf (located 'country', never drawn); one a pull would now drop (world news, opinion, a
    foreign post) goes. Points from a source's own coordinates (agencies, GDELT) are kept. Returns (moved, dropped)."""
    rows = con.execute("SELECT rowid, source, source_id, category, evidence, event_time, url, title, detail, lat, lng, "
                       "located, place FROM events WHERE (evidence = 'headline' AND located != 'point') "
                       "OR (evidence = 'social' AND located IN ('name', 'area'))").fetchall()
    moved, dropped = [], []
    for rowid, source, sid, cat, evidence, when, url, title, detail, *was in rows:
        title, detail = title or "", detail or ""
        if evidence == "social":  # as the pull: the post's text is its detail when longer than a title, else its title
            row = social_row(source, sid, cat, when, detail or title, url)
            loc = row and (row["lat"], row["lng"], row["located"], row["place"])
        else:
            loc = place_of(title, detail) or unplaced(source, url, title, detail)
        if not loc:
            dropped.append((rowid,))
        elif tuple(loc) != tuple(was):
            moved.append((*loc, rowid))
    with con:
        con.executemany("DELETE FROM events WHERE rowid = ?", dropped)
        con.executemany("UPDATE events SET lat = ?, lng = ?, located = ?, place = ?, story = NULL WHERE rowid = ?", moved)
        _group(con)  # a moved report joins the story at its new place
    return len(moved), len(dropped)


# Two reports are one story when their titles share STORY_OVERLAP of their words (Jaccard), they are placed within
# STORY_DEG of each other and their times are within STORY_HOURS. Official rows are each their own story: they are
# distinct events with their own ids, and two quakes' titles ("M 2.6 - 12 km SW of X") share most of their words.
# For the same reason, two titles that both carry numbers must carry the same ones: bots relay quakes as headlines too.
# shortcut: "3 dead" and "toll rises to 5" stay two stories; match numbers by meaning if updates should merge.
STORY_OVERLAP, STORY_DEG, STORY_HOURS = 0.4, 0.25, 36
STORY_STOP = {"the", "and", "for", "with", "from", "after", "over", "into", "amid", "says", "said", "are", "was", "were", "has",
              "have", "its", "his", "her", "their", "new", "philippines", "philippine", "news", "ang", "mga", "nga", "kay",
              "para", "pang", "dahil", "pero", "kung", "this", "that", "not", "but", "who", "what", "how", "why"}


def _words(text):
    return {w for w in re.findall(r"\w+", (text or "").lower()) if len(w) > 2 and w not in STORY_STOP}


def _numbers(text):
    return set(re.findall(r"\d+(?:\.\d+)?", text or ""))


def _group(con):
    """Give every row without a story one: the story of the most alike earlier report, else its own rowid.
    shortcut: one query per new row over the time window, fine at the Philippines' few hundred reports a day;
    index the words if a heavy GDELT backfill becomes slow."""
    # nationwide or placed, never both in one story; an old table being upgraded may have no located column yet
    country = "located = 'country'" if "located" in {r[1] for r in con.execute("PRAGMA table_info(events)")} else "0"
    rows = con.execute(f"SELECT rowid, evidence, event_time, lat, lng, title, {country} FROM events WHERE story IS NULL "
                       "ORDER BY event_time, rowid").fetchall()
    for rowid, evidence, t, lat, lng, title, nationwide in rows:
        mine, nums, story, best = _words(title), _numbers(title), rowid, STORY_OVERLAP
        if evidence != "official" and mine:
            for other, other_title in con.execute(
                    "SELECT story, title FROM events WHERE story IS NOT NULL AND evidence != 'official' "
                    f"AND event_time BETWEEN datetime(?, '-{STORY_HOURS} hours') AND datetime(?, '+{STORY_HOURS} hours') "
                    f"AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ? AND ({country}) = ?",
                    (t, t, lat - STORY_DEG, lat + STORY_DEG, lng - STORY_DEG, lng + STORY_DEG, nationwide)):
                theirs, their_nums = _words(other_title), _numbers(other_title)
                if nums and their_nums and nums != their_nums:
                    continue
                overlap = len(mine & theirs) / len(mine | theirs) if theirs else 0
                if overlap >= best:
                    story, best = other, overlap
        con.execute("UPDATE events SET story = ? WHERE rowid = ?", (story, rowid))


_ready = set()  # files already in WAL mode with the current schema: later connections skip the setup


def connect(path=None):
    path = path or DB_PATH
    con = sqlite3.connect(path, timeout=30)
    if path in _ready:  # the server connects once per request; WAL mode and the schema stay with the file
        return con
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
        if path != ":memory:":  # every in-memory connection is a new, empty database
            _ready.add(path)
        return con
    except BaseException:
        con.close()
        raise


def stamp():
    """Now, as a seen_at value."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def upsert(con, rows, seen=None):
    """rows: dicts with any of COLUMNS (source, source_id, category, event_time, lat, lng required).
    Re-ingesting the same source event replaces its fields; seen_at keeps the first time it was stored."""
    seen = seen or stamp()

    def row(r):
        r = DEFAULTS | r | {"evidence": evidence_of(r["source"]), "seen_at": seen}
        if r["time_precision"] == "exact":  # nothing happened after we got it: GDELT stamps a slot's end, some feeds post-date
            r["event_time"] = min(r["event_time"], seen[:19])
        return r
    # a headline or post keeps its first time: Google News re-dates a story it lists again, which put old stories back on
    # top as new. Other kinds move on (EONET's time is its latest observation).
    sets = [f"{c} = excluded.{c}" if c != "event_time" else
            "event_time = CASE WHEN excluded.time_kind IN ('published', 'posted') "
            "THEN MIN(events.event_time, excluded.event_time) ELSE excluded.event_time END" for c in COLUMNS[2:]]
    con.executemany(f"INSERT INTO events ({', '.join(COLUMNS)}, seen_at) VALUES ({', '.join(':' + c for c in COLUMNS)}, :seen_at) "
                    f"ON CONFLICT (source, source_id) DO UPDATE SET {', '.join(sets)}",
                    [row(r) for r in rows])
    _group(con)  # the new rows; a replaced row keeps its story
    con.commit()
    return len(rows)


def delay_min(con, seen, sources):
    """Median minutes from event_time to arrival, over the exact-time rows of these sources first stored at `seen`."""
    d = [r[0] for r in con.execute(
        f"SELECT (julianday(seen_at) - julianday(event_time)) * 1440 FROM events WHERE seen_at = ? "
        f"AND time_precision = 'exact' AND source IN ({','.join('?' * len(sources))})", (seen, *sources))]
    return round(statistics.median(d)) if d else None


def covered(con):
    return set(con.execute("SELECT source, month FROM coverage"))


def mark_covered(con, source, month):
    con.execute("INSERT OR IGNORE INTO coverage VALUES (?, ?)", (source, month))
    con.commit()


def newest(con, source):
    """Latest stored event_time of one source, or None."""
    return con.execute("SELECT MAX(event_time) FROM events WHERE source = ?", (source,)).fetchone()[0]


OLDEST = date(1900, 1, 1)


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
    # a year typed digit by digit into a date input passes through 0002, 0020, 0202: each would queue history back to it
    if start < OLDEST:
        raise ValueError(f"start before {OLDEST}")
    cats = [c for c in one("categories", "").split(",") if c] or list(CATEGORIES)
    bad = [c for c in cats if c not in CATEGORIES]
    if bad:
        raise ValueError(f"unknown categories: {bad}")
    evidence = [e for e in one("evidence", "").split(",") if e] or list(EVIDENCE)
    bad = [e for e in evidence if e not in EVIDENCE]
    if bad:
        raise ValueError(f"unknown evidence: {bad}")
    # bbox = west,south,east,north. Leaflet can report longitudes past +-180 when the world wraps.
    # shortcut: clamps to one world copy, so a view straddling the antimeridian shows one side only.
    w, s, e, n = (float(v) for v in one("bbox", "-180,-90,180,90").split(","))
    bbox = (max(w, -180.0), max(s, -90.0), min(e, 180.0), min(n, 90.0))
    zoom = min(max(int(one("zoom", "2")), 0), 20)
    hours = int(one("hours", "0"))  # 24: only the last 24 hours of the days asked for, not "today since midnight"
    if not 0 <= hours <= 24 * 366:
        raise ValueError("hours out of range")
    scope = one("scope", "map")  # map: placed reports in bbox; nationwide: the reports that name no place, anywhere
    if scope not in ("map", "nationwide"):
        raise ValueError("scope must be map or nationwide")
    return {"start": start, "end": end, "tz": tz, "cats": cats, "evidence": evidence, "bbox": bbox, "zoom": zoom, "hours": hours,
            "scope": scope}


def utc_bounds(f):
    """The viewer's local days [start 00:00, end+1 00:00) as UTC store times, starting no earlier than `hours` ago if given."""
    def at(d):
        return (datetime.combine(d, time()) + timedelta(minutes=f["tz"])).strftime("%Y-%m-%d %H:%M:%S")
    lo = at(f["start"])
    if f.get("hours"):
        lo = max(lo, (datetime.now(timezone.utc) - timedelta(hours=f["hours"])).strftime("%Y-%m-%d %H:%M:%S"))
    return lo, at(f["end"] + timedelta(days=1))


def _where(f):
    sql = (f"category IN ({','.join('?' * len(f['cats']))}) AND evidence IN ({','.join('?' * len(f['evidence']))}) "
           "AND event_time >= ? AND event_time < ? ")
    args = [*f["cats"], *f["evidence"], *utc_bounds(f)]
    if f.get("scope") == "nationwide":
        return sql + "AND located = 'country'", args
    w, s, e, n = f["bbox"]  # nationwide rows sit on one stand-in point: they would pile into a false hotspot
    return sql + "AND located != 'country' AND lat BETWEEN ? AND ? AND lng BETWEEN ? AND ?", [*args, s, n, w, e]


def heatmap(con, f):
    """Server-side grid aggregation: [[lat, lng, stories], ...] with cells ~16px wide at the given zoom. Stories, not rows:
    one event in six outlets is one event.
    Cells near the heat radius keep blobs from piling up: at 4px, ~200 overlapped per pixel and everything saturated."""
    cell = 360 / 2 ** f["zoom"] / 16
    sql, args = _where(f)
    rows = con.execute(
        f"SELECT ROUND(lat / ?) * ?, ROUND(lng / ?) * ?, COUNT(DISTINCT story) FROM events WHERE {sql} GROUP BY 1, 2",
        [cell, cell, cell, cell, *args],
    ).fetchall()
    return [list(r) for r in rows]


def events(con, f, limit=1000):
    """Raw events for the list and the dots, newest first, with every field, plus story and how many sources carry it:
    outlets and posters for headlines and posts (Google News lists many outlets), else feeds."""
    sql, args = _where(f)
    sources = ("(SELECT COUNT(DISTINCT CASE WHEN s.evidence IN ('headline', 'social') THEN COALESCE(s.actors, s.source) "
               "ELSE s.source END) FROM events s WHERE s.story = events.story) AS sources")
    cur = con.execute(f"SELECT {', '.join(COLUMNS)}, story, {sources} FROM events WHERE {sql} ORDER BY event_time DESC LIMIT ?",
                      [*args, limit])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur]


def meta(con, f=None):
    """Topics, evidence levels and categories with story counts per evidence level, and story counts per way of placing
    (within f's date range when given, else all stored), plus first/last event time."""
    where, args = "", []
    if f:
        where, args = "WHERE event_time >= ? AND event_time < ?", list(utc_bounds(f))
    by = {}
    for cat, ev, n in con.execute(f"SELECT category, evidence, COUNT(DISTINCT story) FROM events {where} GROUP BY 1, 2", args):
        by.setdefault(cat, {})[ev] = n
    first, last = con.execute("SELECT MIN(event_time), MAX(event_time) FROM events").fetchone()
    # placement counts follow the chosen categories (the landing leaves satellite fire hotspots out, as the map does)
    cats = f"{'AND' if where else 'WHERE'} category IN ({','.join('?' * len(f['cats']))})" if f else ""
    located = dict(con.execute(f"SELECT located, COUNT(DISTINCT story) FROM events {where} {cats} GROUP BY 1",
                               args + (f["cats"] if f else [])))
    return {
        "topics": [{"id": k, "label": v} for k, v in TOPICS.items()],
        "evidence": [{"id": k, "label": v} for k, v in EVIDENCE.items()],
        "categories": [{"id": k, "label": v, "topic": k.split(".")[0], "count": sum(by.get(k, {}).values()),
                        "evidence": by.get(k, {})} for k, v in CATEGORIES.items()],
        "located": located,  # how the reports were placed: point, area, name, outlet, country -> stories
        "first": first,
        "last": last,
    }
