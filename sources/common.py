"""Shared helpers for every source: HTTP with retries, time formats, small text utilities."""
import html
import http.client
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

UA = {"User-Agent": "heatmap-activities/0.1"}


try:  # Windows' store can reject newer Let's Encrypt chains (EONET); certifi's bundle accepts them
    import certifi
    TLS = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    TLS = None


def get(url, tries=3, headers=None, data=None, timeout=90):
    for i in range(tries):
        try:  # GDACS is slow and sometimes stalls; a retry usually goes through
            req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout, context=TLS) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:  # 404 (missing GDELT slot) is final
                raise
        # urlopen wraps DNS/reset/timeout in URLError; HTTPException is a body cut short (IncompleteRead), not an OSError
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException):
            if i == tries - 1:
                raise
        time.sleep(2 ** i)  # back off: an instant retry after a 429 or an overload is refused again


class Partial(Exception):
    """Part of a fetch failed; rows holds what arrived. ingest.pull stores the rows and still reports the error, so a
    history month with a hole in it is tried again instead of being marked done."""
    def __init__(self, rows, message):
        super().__init__(message)
        self.rows = rows


def each(label, items, fetch):
    """The rows of fetch(item) for every item, one after the other. A dead item is logged and the rest still load (as do
    the rows it gave before it failed); when every item fails, so does the pull."""
    rows, errors = [], []
    for item in items:
        try:
            for r in fetch(item):
                rows.append(r)
        except Exception as e:
            errors.append(f"{item}: {type(e).__name__}: {e}")
    if errors and len(errors) == len(items):
        raise RuntimeError("; ".join(errors))
    for err in errors:
        print(f"{label}: skipped {err}", file=sys.stderr)
    return dedup(rows)


def ts(dt):
    """datetime -> store format in UTC. A naive time is taken as UTC (astimezone would read it as this PC's local time)."""
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def iso(s):
    """'2026-11-23T19:00:00Z' or any ISO time with an offset -> store format (converted, not relabelled, to UTC)."""
    return ts(datetime.fromisoformat(s.replace("Z", "+00:00")))


def centroid(ring):
    """(lng, lat) average of a GeoJSON polygon's outer ring."""
    return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)


def strip_html(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).split())


def join(*parts):
    """The parts that are not empty as one line, or None."""
    return " · ".join(p for p in parts if p) or None


def dedup(rows):
    # one post can match several search words. Keyed like the store: two outlets with the same headline are two rows.
    return list({(r["source"], r["source_id"]): r for r in rows if r}.values())


def noon(d):
    """A date-only time in store format. Stored at 12:00 UTC so it stays on the same local day from UTC-12 to UTC+12."""
    return f"{d:%Y-%m-%d} 12:00:00"


def timed(dt, day_only=False):
    """(event_time, time_precision) for an aware or UTC-naive datetime."""
    return (noon(dt), "day") if day_only else (ts(dt), "exact")
