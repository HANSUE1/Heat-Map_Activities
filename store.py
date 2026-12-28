"""SQLite event store: schema, shared category taxonomy, filter parsing and heatmap queries."""
import os
import re
import sqlite3
import statistics
import time as time_module  # `time` is the datetime class here
from datetime import date, datetime, time, timedelta, timezone

import region
from sources.gdelt import confirmed
from sources.keywords import NEWS_WORDS, word_category
from sources.news import SOCIAL_OUTLETS, file_headline, undated
from sources.social import page_row, social_row, without_handle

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
    "news": "Other serious news",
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
    "crime.drugs": "Illegal drugs / smuggling",
    "crime.corruption": "Corruption / fraud",
    "health.disease": "Disease / outbreak",
    "politics.election": "Elections / vote-buying",
    "mobility.traffic": "Traffic / road closure",
    "mobility.crash": "Road crash",
    "mobility.strike": "Transport strike",
    "news.other": "Deaths, accidents, probes",  # bad news of no one kind above (keywords.SERIOUS)
}

# Evidence, most to least reliable -> label. Set from the source on every upsert (evidence_of), never by the source module.
EVIDENCE = {
    "official": "Official & measured",  # agencies, sensors, UCDP's and ACLED's curated events
    "headline": "News headline",        # Google News and outlet feeds, filed by a word in the headline
    "coded": "Machine-coded news",      # GDELT: events a program read out of news articles
    "social": "Social post",            # public posts, filed by a word in the post
}
PAGE_SOURCES = ("telegram", "facebook", "instagram", "reddit")  # read from listed pages: social.page_row
STRANGERS = ("mastodon", "bluesky", "x")  # posts by anyone, found by a search word
SOCIAL_SOURCES = (*STRANGERS, *PAGE_SOURCES)
# A stranger's post is no claim to map alone: it shows once an outlet, an agency or a listed page reports the same kind of
# event within about 25 km and two days. It is stored either way, as the report that backs it may come later.
BACKED = (f"(source NOT IN {STRANGERS} OR EXISTS (SELECT 1 FROM events b WHERE b.source NOT IN {STRANGERS} "
          "AND b.category = events.category AND b.located != 'country' "
          "AND b.event_time BETWEEN datetime(events.event_time, '-48 hours') AND datetime(events.event_time, '+48 hours') "
          "AND ABS(b.lat - events.lat) < 0.25 AND ABS(b.lng - events.lng) < 0.25))")


def evidence_of(source):
    if source == "gdelt":
        return "coded"
    if source.startswith(("google-news", "rss-")):  # google-news-search: rows of the old search adapter
        return "headline"
    return "social" if source in SOCIAL_SOURCES else "official"


SCHEMA_VERSION = 12
SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    source         TEXT NOT NULL,
    source_id      TEXT NOT NULL,
    category       TEXT NOT NULL,  -- topic.subtype, one of CATEGORIES
    evidence       TEXT NOT NULL DEFAULT 'official',  -- one of EVIDENCE, from the source (evidence_of)
    event_time     TEXT NOT NULL,  -- UTC 'YYYY-MM-DD HH:MM:SS', compared as text. The time the map filters on.
    time_kind      TEXT NOT NULL,  -- what event_time is: occurred, observed, detected, issued, reported, published, posted
    time_precision TEXT NOT NULL,  -- exact, day or week. Day and week times are stored at 12:00 UTC, a
                                   -- headline's at the midnight its feed gave: noon would put today's in the future
    reported_time  TEXT,           -- UTC, when the source published it, if that differs
    lat            REAL NOT NULL,
    lng            REAL NOT NULL,
    located        TEXT NOT NULL,  -- point (the source's coordinates), area (centre of a region or named province), name (a
                                   -- town or district named in the text), country (the text names no place: the Nationwide
                                   -- shelf, kept off the heat and the bbox). outlet: a paper's home city, until Dec 2026
    title          TEXT,
    detail         TEXT,           -- the source's own description or summary
    place          TEXT,
    country        TEXT,
    severity       TEXT,           -- magnitude, alert level, intensity...
    deaths         INTEGER,
    actors         TEXT,           -- who was involved, when the source says, never a post's author
    url            TEXT,
    seen_at        TEXT,           -- UTC, when this store first got it (to the microsecond), NULL for rows stored before v4
    story          INTEGER,        -- rowid of the first report of the same story (_group): one event, however many outlets
    PRIMARY KEY (source, source_id)
);
CREATE INDEX IF NOT EXISTS events_cat_ev_time ON events (category, evidence, event_time);
CREATE INDEX IF NOT EXISTS events_time ON events (event_time);  -- MIN/MAX and newest-first without a full scan
CREATE INDEX IF NOT EXISTS events_source_time ON events (source, event_time);  -- newest(): the collector asks every 30 s
CREATE INDEX IF NOT EXISTS events_seen ON events (seen_at);  -- the rows one pull added, for its delay
CREATE INDEX IF NOT EXISTS events_story ON events (story);  -- how many sources carry each listed report
-- history months already fetched per source ('2005-01'), so a backfill never downloads a month twice
CREATE TABLE IF NOT EXISTS coverage (source TEXT NOT NULL, month TEXT NOT NULL, PRIMARY KEY (source, month));
-- first lines of the articles read for a place (news.read_leads), so no page is asked for twice
CREATE TABLE IF NOT EXISTS articles (url TEXT PRIMARY KEY, lead TEXT NOT NULL, read_at TEXT NOT NULL);
"""
COLUMNS = ("source", "source_id", "category", "evidence", "event_time", "time_kind", "time_precision", "reported_time", "lat", "lng",
           "located", "title", "detail", "place", "country", "severity", "deaths", "actors", "url")
DEFAULTS = {c: None for c in COLUMNS} | {"time_kind": "occurred", "time_precision": "exact", "located": "point"}


def _migrate(con):
    """v1 (one time field, title/detail only) -> v2. The old rows are kept as events_v1 and the data is collected
    again in the new shape: history months are forgotten so they are fetched anew.
    v2 -> v3: adds the evidence column and moves categories to topic.subtype, in place (_refile); nothing is fetched again.
    v3 -> v4: adds seen_at, in place; older rows keep NULL (their arrival time is unknown).
    v4 -> v5: adds story and groups the stored rows (_group).
    v5 -> v6: the search adapter's headlines were filed official, so never grouped: _refile files and regroups them.
    v7 -> v8: Google News' reposts of Facebook or YouTube posts go.
    v9 -> v10: posts lose their author and all text past the title, for good; X links lose the handle.
    v10 -> v11: so do the links and ids of the other sites' posts (social.without_handle), as a pull now stores them.
    v11 -> v12: the same again: Mastodon posts get one key for every form of their address, and double rows merge.
    Where a report sits is not an upgrade step: replace_all places every stored report again at each server start.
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
            if "actors" in cols:  # v7 -> v8, as a pull now drops them (news.SOCIAL_OUTLETS)
                con.execute(f"DELETE FROM events WHERE source = 'google-news' AND actors IN "
                            f"({','.join('?' * len(SOCIAL_OUTLETS))})", tuple(SOCIAL_OUTLETS))
                con.execute("UPDATE events SET actors = NULL, detail = NULL WHERE evidence = 'social'")  # v9 -> v10
                con.execute("UPDATE events SET url = 'https://x.com/i/status/' || source_id WHERE source = 'x'")
                con.executemany("UPDATE OR REPLACE events SET source_id = ?, url = ? WHERE rowid = ?",  # v10 -> v12
                                [(*without_handle(s, sid, url), i) for i, s, sid, url in con.execute(
                                    "SELECT rowid, source, source_id, url FROM events WHERE evidence = 'social'").fetchall()])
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


def replace_all(con):
    """Every report placed from its own words (headlines, posts) is placed again with today's rules, so a fix to the
    gazetteer or the filters reaches the stored reports too: server.py runs it at each start. One that names no place
    goes on the Nationwide shelf (located 'country', never drawn); one a pull would now drop (world news, opinion, sport and
    showbiz, a foreign post) goes. Headlines and pages' posts are filed again by topic too. So are GDELT's rows, by the headline in
    their link (gdelt.confirmed). Points from an agency's own coordinates are kept. Returns (moved, dropped)."""
    rows = con.execute("SELECT rowid, source, source_id, category, evidence, event_time, url, title, detail, lat, lng, "
                       "located, place, actors FROM events WHERE (evidence = 'headline' AND located != 'point') "
                       # a title of 200 characters was cut: the place may have been named past the cut, so the post stays as placed
                       "OR (evidence = 'social' AND located IN ('name', 'area') AND LENGTH(title) < 200)").fetchall()
    moved, dropped, refiled, retitled = [], [], [], []
    dates = [(r[0],) for r in rows if r[4] == "headline" and undated(r[1], r[5])]
    for rowid, source, sid, cat, evidence, when, url, title, detail, *was, actors in rows:
        title, detail = title or "", detail or ""
        if evidence == "social":
            # a page's post by the pages' rule; one a browser captured or a bridge relayed may only pass the other, by a
            # search word in it: with the stored category instead, a post misfiled once could never be dropped or refiled
            row = source in PAGE_SOURCES and page_row(source, sid, when, title, url)
            now = word_category(title) if source in PAGE_SOURCES else cat
            row = row or (now and social_row(source, sid, now, when, title, url))
            loc = row and (row["lat"], row["lng"], row["located"], row["place"])
            if row and row["category"] != cat:
                refiled.append((row["category"], rowid))
        else:
            now, loc = file_headline(source, actors, url, title, detail) or (None, None)
            if loc and now != cat:
                refiled.append((now, rowid))
        # as ingest.pull: a place outside the region (a post's map link abroad) goes, so a restart never keeps what a pull drops
        if not loc or (loc[2] != "country" and not region.keep(loc[0], loc[1])):
            dropped.append((rowid,))
        elif tuple(loc) != tuple(was):
            moved.append((*loc, rowid))
    for rowid, url, cat, title, *was in con.execute("SELECT rowid, url, category, title, lat, lng, located, place FROM events WHERE source = 'gdelt'"):
        row = confirmed({"url": url})
        if not row or not region.keep(row["lat"], row["lng"]):
            dropped.append((rowid,))
            continue
        if row["category"] != cat:
            refiled.append((row["category"], rowid))
        if row["title"] != title:
            retitled.append((row["title"], rowid))
        loc = [row[k] for k in ("lat", "lng", "located", "place")]
        if loc != was:
            moved.append((*loc, rowid))
    with con:
        con.executemany("DELETE FROM events WHERE rowid = ?", dropped)
        con.executemany("UPDATE events SET category = ? WHERE rowid = ?", refiled)
        con.executemany("UPDATE events SET title = ? WHERE rowid = ?", retitled)
        # stored before a date-only time was told from a clock time (news.undated, hazards.date_only)
        con.executemany("UPDATE events SET time_precision = 'day' WHERE rowid = ?", dates)
        con.execute("UPDATE events SET event_time = DATE(event_time, '+5 hours') || ' 12:00:00', time_precision = 'day' "
                    "WHERE source = 'gdacs' AND category = 'disaster.flood' AND time_precision = 'exact' AND event_time LIKE '%:00:00'")
        # EMSC's quakes were stored with the region alone for a title; a pull now puts the magnitude first (hazards.parse_emsc)
        con.execute("UPDATE events SET title = 'M ' || SUBSTR(severity, 2) || ' - ' || title "
                    "WHERE source = 'emsc' AND severity LIKE 'M%' AND title = place")
        con.execute("UPDATE events SET detail = NULL WHERE source = 'gdelt'")  # "Coded as: ...": the code is no longer used
        # GMA's stories were stored with their feed's id for a link; its site finds a story by the number
        con.execute("UPDATE events SET url = 'https://www.gmanetwork.com/news/story/' || SUBSTR(source_id, INSTR(source_id, 'story-') + 6) "
                    "WHERE source = 'rss-gma' AND url LIKE 'tag:%'")
        # a post nobody can open is no claim: a pull stores none (social._row), these are from before
        dropped += con.execute("SELECT rowid FROM events WHERE evidence = 'social' AND url IS NULL").fetchall()
        con.execute("DELETE FROM events WHERE evidence = 'social' AND url IS NULL")
        twins = _drop_twins(con)
        con.executemany("UPDATE events SET lat = ?, lng = ?, located = ?, place = ?, story = NULL WHERE rowid = ?", moved)
        # a dropped report may have been the first of its story: the rest are grouped again, else a new row that reuses
        # the freed rowid would join a story it has nothing to do with
        con.execute("UPDATE events SET story = NULL WHERE story NOT IN (SELECT rowid FROM events)")
        _group(con)  # a moved report joins the story at its new place
    return len(moved), len(dropped) + twins


def _drop_twins(con):
    """Delete EMSC's copy of a quake USGS also has; returns how many. EMSC often lists a quake first, so when it was
    pulled there was no USGS solution to compare it with (hazards.parse_emsc, the same 2 minutes and 1 degree)."""
    return con.execute("DELETE FROM events WHERE source = 'emsc' AND EXISTS (SELECT 1 FROM events u WHERE u.source = 'usgs' "
                       "AND u.event_time BETWEEN datetime(events.event_time, '-119 seconds') AND datetime(events.event_time, '+119 seconds') "
                       "AND ABS(u.lat - events.lat) < 1 AND ABS(u.lng - events.lng) < 1)").rowcount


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
    # top as new. Its precision stays with it. Other kinds move on (EONET's time is its latest observation).
    first = "excluded.time_kind IN ('published', 'posted') AND events.event_time <= excluded.event_time"
    sets = [f"{c} = CASE WHEN {first} THEN events.{c} ELSE excluded.{c} END" if c in ("event_time", "time_precision") else
            f"{c} = excluded.{c}" for c in COLUMNS[2:]]
    con.executemany(f"INSERT INTO events ({', '.join(COLUMNS)}, seen_at) VALUES ({', '.join(':' + c for c in COLUMNS)}, :seen_at) "
                    f"ON CONFLICT (source, source_id) DO UPDATE SET {', '.join(sets)}",
                    [row(r) for r in rows])
    if any(r["source"] in ("usgs", "emsc") for r in rows):
        _drop_twins(con)
    _group(con)  # the new rows; a replaced row keeps its story
    con.commit()
    return len(rows)


def article_leads(con, urls):
    """{url: lead} of the articles already read."""
    return {u: r[0] for u in urls if (r := con.execute("SELECT lead FROM articles WHERE url = ?", (u,)).fetchone())}


def save_leads(con, leads):
    """Keep what was read. Rows older than 60 days go: no feed lists a story that long."""
    con.executemany("INSERT OR REPLACE INTO articles VALUES (?, ?, ?)", [(u, lead, stamp()) for u, lead in leads.items()])
    con.execute("DELETE FROM articles WHERE read_at < datetime('now', '-60 days')")
    con.commit()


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
    if end < OLDEST or end.year > 9000:  # the week before it and the day after it must be dates Python has (years 1 to 9999)
        raise ValueError("end out of range")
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
    try:
        w, s, e, n = (float(v) for v in one("bbox", "-180,-90,180,90").split(","))
        if not (w <= e and s <= n):  # "nan" is a float too, and compares false
            raise ValueError
    except ValueError:
        raise ValueError("bbox must be west,south,east,north") from None
    bbox = (max(w, -180.0), max(s, -90.0), min(e, 180.0), min(n, 90.0))
    zoom = min(max(int(one("zoom", "2")), 0), 20)
    hours = int(one("hours", "0"))  # 24: only the last 24 hours of the days asked for, not "today since midnight"
    if not 0 <= hours <= 24 * 366:
        raise ValueError("hours out of range")
    scope = one("scope", "map")  # map: placed reports in bbox; nationwide: the reports that name no place, anywhere
    if scope not in ("map", "nationwide"):
        raise ValueError("scope must be map or nationwide")
    words = one("q", "").split()
    if len(words) > 10:
        raise ValueError("q: at most 10 words")
    return {"start": start, "end": end, "tz": tz, "cats": cats, "evidence": evidence, "bbox": bbox, "zoom": zoom, "hours": hours,
            "scope": scope, "words": words}


def utc_bounds(f):
    """The viewer's local days [start 00:00, end+1 00:00) as UTC store times, starting no earlier than `hours` ago if given."""
    def at(d):
        return (datetime.combine(d, time()) + timedelta(minutes=f["tz"])).strftime("%Y-%m-%d %H:%M:%S")
    lo = at(f["start"])
    if f.get("hours"):
        lo = max(lo, (datetime.now(timezone.utc) - timedelta(hours=f["hours"])).strftime("%Y-%m-%d %H:%M:%S"))
    return lo, at(f["end"] + timedelta(days=1))


def _matching(f):
    """("AND ...", args) for the reports whose title, text or place holds every search word, in any order."""
    # shortcut: LIKE reads every row in the date range and folds only A-Z; use FTS5 if searches get slow
    likes = ["%" + re.sub(r"([\\%_])", r"\\\1", w) + "%" for w in f["words"]]
    return "AND COALESCE(title, '') || ' ' || COALESCE(detail, '') || ' ' || COALESCE(place, '') LIKE ? ESCAPE '\\' " * len(likes), likes


def _where(f):
    match, words = _matching(f)
    sql = (f"category IN ({','.join('?' * len(f['cats']))}) AND evidence IN ({','.join('?' * len(f['evidence']))}) "
           f"AND event_time >= ? AND event_time < ? AND {BACKED} {match}")
    args = [*f["cats"], *f["evidence"], *utc_bounds(f), *words]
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
    outlets for headlines (Google News lists many), else feeds: posts on one site count once, their authors are not stored."""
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
    where, args = f"WHERE {BACKED}", []
    if f:
        match, words = _matching(f)
        where, args = f"WHERE event_time >= ? AND event_time < ? AND {BACKED} {match}", [*utc_bounds(f), *words]
    by = {}
    for cat, ev, n in con.execute(f"SELECT category, evidence, COUNT(DISTINCT story) FROM events {where} GROUP BY 1, 2", args):
        by.setdefault(cat, {})[ev] = n
    first, last = con.execute("SELECT MIN(event_time), MAX(event_time) FROM events").fetchone()
    # placement counts follow the chosen categories (the landing leaves satellite fire hotspots out, as the map does)
    cats = f"AND category IN ({','.join('?' * len(f['cats']))})" if f else ""
    located = dict(con.execute(f"SELECT located, COUNT(DISTINCT story) FROM events {where} {cats} GROUP BY 1",
                               args + (f["cats"] if f else [])))
    return {
        "topics": [{"id": k, "label": v} for k, v in TOPICS.items()],
        "evidence": [{"id": k, "label": v} for k, v in EVIDENCE.items()],
        "categories": [{"id": k, "label": v, "topic": k.split(".")[0], "count": sum(by.get(k, {}).values()),
                        "evidence": by.get(k, {})} for k, v in CATEGORIES.items()],
        "located": located,  # how the reports were placed: point, area, name, country -> stories
        "first": first,
        "last": last,
    }
