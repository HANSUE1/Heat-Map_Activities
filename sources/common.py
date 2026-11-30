"""Shared helpers for every source: HTTP with retries, time formats, small text utilities."""
import html
import re
import ssl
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


def get(url, tries=3, headers=None, data=None):
    for i in range(tries):
        try:  # GDACS is slow and sometimes stalls; a retry usually goes through
            req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=90, context=TLS) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or i == tries - 1:  # 404 (missing GDELT slot) is final
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):  # urlopen wraps DNS/reset/timeout in URLError
            if i == tries - 1:
                raise
        time.sleep(2 ** i)  # back off: an instant retry after a 429 or an overload is refused again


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


def dedup(rows):
    # one post can match several search words. Keyed like the store: two outlets with the same headline are two rows.
    return list({(r["source"], r["source_id"]): r for r in rows if r}.values())


def noon(d):
    """A date-only time in store format. Stored at 12:00 UTC so it stays on the same local day from UTC-12 to UTC+12."""
    return f"{d:%Y-%m-%d} 12:00:00"


def timed(dt, day_only=False):
    """(event_time, time_precision) for an aware or UTC-naive datetime."""
    return (noon(dt), "day") if day_only else (ts(dt), "exact")
