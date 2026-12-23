"""Background data collection for server.py, so the map fills itself:

- live: on start, catch up from the newest stored event, then pull every few minutes. Each feed runs on its own
  thread and schedule: earthquakes more often, slow-changing feeds (GVP, FIRMS, ACLED) less,
  and a slow pull never holds up the others.
- history: when the map asks for dates older than the live window, fetch those months (USGS, EONET,
  Google News), newest month first. Months already stored are skipped, so this runs once per month.

The state of every feed is kept for /api/status, which the map's Sources tab shows.
"""
import collections
import math
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone

import ingest
import store

AUTO_HISTORY = ("usgs", "eonet", "google-news")  # light enough to fetch on demand; gdelt stays CLI-only
LIVE_WINDOW_DAYS = 30
# name prefix -> seconds between pulls; others every `every_min`. USGS and EMSC update within minutes of a quake.
EVERY_S = {"usgs": 120, "emsc": 120, "gvp": 6 * 3600, "firms": 1800, "gdacs": 900, "alerthub": 900, "acled": 6 * 3600,
           "ucdp": 24 * 3600,  # 17 MB, new once a month
           # one page at a time, some 50 pages: gentle on sites that ask for no robots at all
           "telegram": 600, "facebook": 1200, "instagram": 1800, "reddit": 1800}
TICK_S = 30  # how often the live thread starts the pulls that are due
RETRY_S = 900  # a history month that failed is tried again at most this often


def history_sources():
    """ACLED joins the on-demand history when an account is set: one request a month."""
    return AUTO_HISTORY + (("acled",) if os.environ.get("ACLED_EMAIL") and os.environ.get("ACLED_PASSWORD") else ())


def error_kind(error):
    """Failure class of a pull error string ("HTTPError: HTTP Error 403: Forbidden", ...), for /api/status.

    The class says what to do next, never to retry harder: rate_limit and network/server are transient (the next
    scheduled pull is the retry), auth and not_found need credentials or a fixed feed URL, parse means the feed
    changed shape. None when there is no error."""
    if not error:
        return None
    e = error.lower()
    if re.search(r"\b429\b", e) or "too many requests" in e or "rate limit" in e:
        return "rate_limit"
    if re.search(r"\b(401|403)\b", e) or "unauthorized" in e or "forbidden" in e or "permission" in e:
        return "auth"
    if re.search(r"\b(404|410)\b", e) or "not found" in e:
        return "not_found"
    if re.search(r"\b(500|502|503|504)\b", e) or "bad gateway" in e or "service unavailable" in e:
        return "server"
    if any(w in e for w in ("urlerror", "timed out", "timeout", "connection", "urlopen error", "name or service", "ssl", "eof occurred", "incompleteread")):
        return "network"
    if any(w in e for w in ("parseerror", "jsondecodeerror", "no element found", "mismatched tag", "expecting value")):
        return "parse"
    return "other"


def utc_now():
    return datetime.now(timezone.utc)


def catch_up(con, now):
    """(days, gdelt_hours): pull far enough back to cover the gap since the newest stored event."""
    def gap(source):
        t = store.newest(con, source)
        return now - datetime.fromisoformat(t).replace(tzinfo=timezone.utc) if t else None
    usgs, gdelt = gap("usgs"), gap("gdelt")
    days = LIVE_WINDOW_DAYS if usgs is None else min(LIVE_WINDOW_DAYS, max(1, math.ceil(usgs / timedelta(days=1)) + 1))
    hours = 168 if gdelt is None else min(168, max(1, math.ceil(gdelt / timedelta(hours=1)) + 1))
    return days, hours


class Collector:
    def __init__(self, every_min=5, min_mag=2.5):
        self.every, self.min_mag = every_min * 60, min_mag
        self.lock = threading.Lock()
        self.sources = {}     # name -> {"state", "rows", "error", "at"}
        self.due = {}         # name -> monotonic time its next pull may start
        self.running = set()  # names being pulled now
        self.queue = collections.deque()
        self.history = {"since": None, "done": 0, "total": 0, "failed": 0, "current": None}
        # (source, 'YYYY-MM') -> monotonic time it may be fetched again. The current month is never marked covered (it keeps
        # growing), so without this every map request re-queued it, and each finished month made the map ask again: a loop.
        self.retry_at = {}
        self.wake = threading.Event()

    def start(self):
        threading.Thread(target=self._live, name="live", daemon=True).start()
        threading.Thread(target=self._history, name="history", daemon=True).start()

    def report(self, name, state, rows=None, error=None, delay_min=None, new=None):
        with self.lock:
            prev = self.sources.get(name, {})
            # a feed that is off is missing its credentials/config, not failing: say so in the same field
            kind = "missing_config" if state == "off" else error_kind(error) if state == "failed" else None
            self.sources[name] = {"state": state, "error": error, "at": utc_now().strftime("%Y-%m-%d %H:%M:%S"),
                                  "error_kind": prev.get("error_kind") if state == "running" else kind,
                                  # while running, keep showing the last result
                                  "rows": prev.get("rows") if state == "running" else rows,
                                  "new": prev.get("new") if state == "running" else new,
                                  # a pull with no new rows says nothing about delay: keep the last known one
                                  "delay_min": prev.get("delay_min") if delay_min is None else delay_min}

    # ---- live
    def _live(self):
        while True:
            try:
                self._start_due()
                with self.lock:
                    self.sources.pop("collector", None)  # a past failure is over: stop showing it
            except Exception as e:  # never let the thread die; the Sources tab shows the error
                self.report("collector", "failed", None, f"{type(e).__name__}: {e}")
            time.sleep(TICK_S)

    def _start_due(self):
        con = store.connect()
        try:
            days, hours = catch_up(con, utc_now())
        finally:
            con.close()
        jobs, skipped = ingest.live_jobs(days, hours, self.min_mag)
        for name, why in skipped.items():
            self.report(name, "off", None, why)
        for name, job in jobs.items():
            with self.lock:
                if name in self.running or time.monotonic() < self.due.get(name, 0):
                    continue
                self.running.add(name)
                self.due[name] = time.monotonic() + next((s for p, s in EVERY_S.items() if name.startswith(p)), self.every)
            threading.Thread(target=self._pull, args=(name, job), name=f"pull {name}", daemon=True).start()

    def _pull(self, name, job):
        try:
            con = store.connect()  # one connection per thread: sqlite3 connections are not shared across threads
            try:
                ingest.pull(con, name, job, self.report)
            finally:
                con.close()
        except Exception as e:  # pull reports fetch errors itself; this is the store failing to open
            self.report(name, "failed", None, f"{type(e).__name__}: {e}")
        finally:
            with self.lock:
                self.running.discard(name)

    # ---- history
    def request_history(self, since):
        """Queue every missing month back to `since` (a date). Cheap to call on each map request."""
        if since >= (utc_now() - timedelta(days=LIVE_WINDOW_DAYS)).date():
            return
        with self.lock:
            if (self.queue or self.history["current"]) and self.history["since"] and since >= self.history["since"]:
                return  # already working back at least that far
        con = store.connect()
        try:
            jobs = ingest.history_jobs(con, datetime(since.year, since.month, since.day, tzinfo=timezone.utc), history_sources())
        finally:
            con.close()
        with self.lock:
            jobs = [j for j in jobs if time.monotonic() >= self.retry_at.get((j[0], f"{j[1]:%Y-%m}"), 0)]
            if not jobs:
                return
            for name, s, _ in jobs:  # queued or running: not again until it ends
                self.retry_at[(name, f"{s:%Y-%m}")] = math.inf
            # still working (a month queued, or one being fetched): the older months join the end, newest first is kept
            if self.queue or self.history["current"]:
                self.history.update(since=min(since, self.history["since"]), total=self.history["total"] + len(jobs))
            else:
                self.history.update(since=since, done=0, total=len(jobs), failed=0)
            self.queue.extend(jobs)
        self.wake.set()

    def _history(self):
        while True:
            with self.lock:
                job = self.queue.popleft() if self.queue else None
                self.history["current"] = f"{job[0]} {job[1]:%Y-%m}" if job else None
            if not job:
                self.wake.wait()
                self.wake.clear()
                continue
            name, s, e = job
            try:  # a connection per month: a store that fails to open must not end this thread for good
                con = store.connect()
                try:
                    err = ingest.fetch_month(con, name, s, e, self.min_mag)
                finally:
                    con.close()
            except Exception as ex:
                err = str(ex)
            with self.lock:
                self.history["done"] += 1
                self.history["failed"] += bool(err)
                # fetched: not again this run (the live pulls keep the current month fresh); failed: retry later
                self.retry_at[(name, f"{s:%Y-%m}")] = time.monotonic() + RETRY_S if err else math.inf

    def status(self):
        with self.lock:
            h = dict(self.history)
            h["since"] = h["since"].isoformat() if isinstance(h["since"], date) else None
            waiting = [t for n, t in self.due.items() if n not in self.running]
            next_at = utc_now() + timedelta(seconds=max(0, min(waiting) - time.monotonic())) if waiting else None
            live = {"running": bool(self.running), "next_at": next_at and next_at.strftime("%Y-%m-%d %H:%M:%S")}
            return {"collecting": True, "every_min": self.every / 60, "live": live,
                    "sources": {k: dict(v) for k, v in self.sources.items()}, "history": h,
                    "history_sources": list(history_sources())}
