"""Pull events from every source into the local store (events.db). The sources live in sources/.

Hazards: USGS, NASA EONET and FIRMS, GDACS, Smithsonian GVP, NWS. Crime: five US city police portals.
News: GDELT events, Google News and outlet RSS headlines. Social: Mastodon, plus Bluesky, Reddit and
Telegram when their env vars are set.

Idempotent: re-running replaces events it has seen. Keep it running with --every 5 for a live map,
or schedule it every 15-60 min, e.g.  python ingest.py --days 2 --gdelt-hours 1
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import store
from sources.common import get
from sources.gdelt import fetch_gdelt, fetch_gdelt_days
from sources.hazards import GVP_FEED, NWS_URL, fetch_eonet, fetch_firms, fetch_gdacs, fetch_usgs, parse_gvp_rss, parse_nws
from sources.news import fetch_google_news, fetch_news_feeds
from sources.police import POLICE, fetch_police
from sources.social import fetch_bluesky, fetch_mastodon, fetch_reddit, fetch_telegram


def pull(con, label, job):
    """Run one fetch and store it. Returns True if it failed; one broken feed must not stop the others."""
    try:
        print(f"{label}: {store.upsert(con, job())} events")
        return False
    except Exception as e:
        print(f"{label}: FAILED {type(e).__name__}: {e}", file=sys.stderr)
        return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30, help="window for USGS / EONET (default 30); FIRMS caps at 7 days, GDACS RSS is always ~7 days + ongoing")
    ap.add_argument("--gdelt-hours", type=int, default=168,
                    help="GDELT news backfill, 8 files per hour (default 168 = 7 days, matches the map's default range)")
    ap.add_argument("--min-mag", type=float, default=2.5, help="USGS minimum magnitude (default 2.5)")
    ap.add_argument("--every", type=float, metavar="MIN",
                    help="keep running: after the first pull, pull the last day again every MIN minutes (Ctrl+C stops)")
    ap.add_argument("--since", type=lambda v: datetime.fromisoformat(v).replace(tzinfo=timezone.utc), metavar="YYYY-MM-DD",
                    help="backfill history from this date, one month at a time, newest month first, then do the normal pull")
    ap.add_argument("--history", default="usgs,eonet,google-news", metavar="LIST",
                    help="sources for --since (default usgs,eonet,google-news). Heavy extras: police (5 US cities, "
                         "Chicago from 2001, ~4 GB), gdelt (news events from 2013-04, ~10 MB download per day)")
    a = ap.parse_args()
    failed = backfill(a.since, a.history.split(","), a.min_mag) if a.since else False
    failed = run(a.days, a.gdelt_hours, a.min_mag) or failed
    while a.every:  # live mode: short windows, the upserts make repeats harmless
        time.sleep(a.every * 60)
        print(f"--- {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC")
        run(1, 1, a.min_mag)
    sys.exit(1 if failed else 0)


HISTORY = {  # source -> pull of one past window [start, end)
    "usgs": lambda s, e, mag: fetch_usgs(s, e, mag),
    "eonet": lambda s, e, mag: fetch_eonet(s, e),
    # shortcut: US edition only for history (3 requests a month); add editions if Google allows the extra load
    "google-news": lambda s, e, mag: fetch_google_news(f"after:{s:%Y-%m-%d} before:{e:%Y-%m-%d}", ("US",)),
    "police": lambda s, e, mag: [r for n in POLICE for r in fetch_police(n, s, e)],
    "gdelt": lambda s, e, mag: fetch_gdelt_days(s, e),
}


def months(since, until):
    """Calendar-month windows from until back to since, newest first: a stopped backfill still has the recent years."""
    start = datetime(until.year, until.month, 1, tzinfo=timezone.utc)
    end = until
    while end > since:
        yield max(start, since), end
        end, start = start, (start - timedelta(days=1)).replace(day=1)


def backfill(since, names, min_mag):
    """Store history month by month, so memory stays small and progress shows. Returns True if any month failed."""
    bad = [n for n in names if n not in HISTORY]
    if bad:
        sys.exit(f"--history: unknown {bad}, pick from {list(HISTORY)}")
    con, failed = store.connect(), False
    for s, e in months(since, datetime.now(timezone.utc)):
        for name in names:  # a failed month is logged; re-run with --since to fill it, repeats are harmless
            failed = pull(con, f"{name} {s:%Y-%m}", lambda: HISTORY[name](s, e, min_mag)) or failed
    con.close()
    return failed


def run(days, gdelt_hours, min_mag):
    """One pull of every feed into the store. Returns True if any feed failed."""
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    jobs = {
        "usgs": lambda: fetch_usgs(start, end, min_mag),
        "eonet": lambda: fetch_eonet(start, end),
        "firms": lambda: fetch_firms(days),
        "gdacs": fetch_gdacs,
        "gvp": lambda: list(parse_gvp_rss(get(GVP_FEED))),
        "nws": lambda: list(parse_nws(json.loads(get(NWS_URL)))),
        "gdelt": lambda: fetch_gdelt(gdelt_hours),
        **{f"police-{n}": (lambda n=n: fetch_police(n, start)) for n in POLICE},
        "mastodon": fetch_mastodon,
        "google-news": lambda: fetch_google_news(f"when:{min(days, 7)}d"),
        "news-feeds": fetch_news_feeds,
    }
    env = os.environ.get
    optional = {  # job -> (env vars it needs, job)
        "bluesky": (("BSKY_HANDLE", "BSKY_APP_PASSWORD"), lambda: fetch_bluesky(env("BSKY_HANDLE"), env("BSKY_APP_PASSWORD"))),
        "reddit": (("REDDIT_CLIENT_ID", "REDDIT_SECRET"), lambda: fetch_reddit(env("REDDIT_CLIENT_ID"), env("REDDIT_SECRET"))),
        "telegram": (("TELEGRAM_CHANNELS",), lambda: fetch_telegram(env("TELEGRAM_CHANNELS").split(","))),
    }
    for name, (needs, job) in optional.items():
        if all(env(v) for v in needs):
            jobs[name] = job
        else:
            print(f"{name}: skipped, set {' and '.join(needs)}")
    con = store.connect()
    failed = [pull(con, name, job) for name, job in jobs.items()]
    con.close()
    return any(failed)


if __name__ == "__main__":
    main()
