"""Background data collection for server.py, so the map fills itself:

- live: on start, catch up from the newest stored event, then pull every few minutes. Slow-changing feeds
  (police portals, GVP, FIRMS) are pulled less often.
- history: when the map asks for dates older than the live window, fetch those months (USGS, EONET,
  Google News), newest month first. Months already stored are skipped, so this runs once per month.

The state of every feed is kept for /api/status, which the map's Sources tab shows.
"""
import collections
import math
import os
import threading
import time
from datetime import date, datetime, timedelta, timezone

import ingest
import store

AUTO_HISTORY = ("usgs", "eonet", "google-news")  # light enough to fetch on demand; gdelt and police stay CLI-only
LIVE_WINDOW_DAYS = 30
SLOW = {"police-": 3600, "gvp": 6 * 3600, "firms": 1800, "gdacs": 900, "alerthub": 900, "acled": 6 * 3600}  # name prefix -> min seconds between pulls
RETRY_S = 900  # a history month that failed is tried again at most this often


def history_sources():
    """ACLED joins the on-demand history when an account is set: one request a month."""
    return AUTO_HISTORY + (("acled",) if os.environ.get("ACLED_EMAIL") and os.environ.get("ACLED_PASSWORD") else ())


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
        self.last_try = {}    # name -> monotonic time of the last attempt, for SLOW feeds
        self.queue = collections.deque()
        self.history = {"since": None, "done": 0, "total": 0, "failed": 0, "current": None}
        # (source, 'YYYY-MM') -> monotonic time it may be fetched again. The current month is never marked covered (it keeps
        # growing), so without this every map request re-queued it, and each finished month made the map ask again: a loop.
        self.retry_at = {}
        self.wake = threading.Event()
        self.live_cycle = {"running": False, "next_at": None}

    def start(self):
        threading.Thread(target=self._live, name="live", daemon=True).start()
        threading.Thread(target=self._history, name="history", daemon=True).start()

    def report(self, name, state, rows=None, error=None):
        with self.lock:
            prev = self.sources.get(name, {})
            self.sources[name] = {"state": state, "error": error, "at": utc_now().strftime("%Y-%m-%d %H:%M:%S"),
                                  # while running, keep showing the last result
                                  "rows": prev.get("rows") if state == "running" else rows}

    # ---- live
    def _live(self):
        while True:
            try:
                self._live_once()
                with self.lock:
                    self.sources.pop("collector", None)  # a past failure is over: stop showing it
            except Exception as e:  # never let the thread die; the Sources tab shows the error
                self.report("collector", "failed", None, f"{type(e).__name__}: {e}")
            with self.lock:
                self.live_cycle = {"running": False, "next_at": (utc_now() + timedelta(seconds=self.every)).strftime("%Y-%m-%d %H:%M:%S")}
            time.sleep(self.every)

    def _live_once(self):
        with self.lock:
            self.live_cycle = {"running": True, "next_at": None}
        con = store.connect()
        try:
            days, hours = catch_up(con, utc_now())
            jobs, skipped = ingest.live_jobs(days, hours, self.min_mag, police_days=max(days, 14))  # police lags ~1 week
            for name, why in skipped.items():
                self.report(name, "off", None, why)
            for name, job in jobs.items():
                gap = next((s for p, s in SLOW.items() if name.startswith(p)), 0)
                if time.monotonic() - self.last_try.get(name, -1e9) < gap:
                    continue
                self.last_try[name] = time.monotonic()
                ingest.pull(con, name, job, self.report)
        finally:
            con.close()

    # ---- history
    def request_history(self, since):
        """Queue every missing month back to `since` (a date). Cheap to call on each map request."""
        if since >= (utc_now() - timedelta(days=LIVE_WINDOW_DAYS)).date():
            return
        with self.lock:
            if self.queue and self.history["since"] and since >= self.history["since"]:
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
            if self.queue:  # still working: the older months join the end, newest first is kept
                self.history.update(since=min(since, self.history["since"]), total=self.history["total"] + len(jobs))
            else:
                self.history.update(since=since, done=0, total=len(jobs), failed=0)
            self.queue.extend(jobs)
        self.wake.set()

    def _history(self):
        con = store.connect()
        while True:
            with self.lock:
                job = self.queue.popleft() if self.queue else None
                self.history["current"] = f"{job[0]} {job[1]:%Y-%m}" if job else None
            if not job:
                self.wake.wait()
                self.wake.clear()
                continue
            name, s, e = job
            try:
                err = ingest.fetch_month(con, name, s, e, self.min_mag)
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
            return {"collecting": True, "every_min": self.every / 60, "live": dict(self.live_cycle),
                    "sources": {k: dict(v) for k, v in self.sources.items()}, "history": h,
                    "history_sources": list(history_sources())}
