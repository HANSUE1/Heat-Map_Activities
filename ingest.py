"""Pull Philippine events from every source into the local store (events.db). The sources live in sources/;
region.py decides what counts as the Philippines.

Hazards: USGS and EMSC, NASA EONET and FIRMS, GDACS, Smithsonian GVP, IFRC Alert Hub. Conflict: UCDP, and ACLED (with a
free account). News: GDELT events, Google News (Philippines edition) and Philippine outlet feeds. Social: Mastodon,
Bluesky, Telegram channels, Facebook pages, Instagram accounts and subreddits (through Google News). --captures stores the X, Instagram
and Facebook posts in feeds you scrolled with examples/capture_json.py; run_social_captures does the scrolling itself
(server.py runs it every CAPTURE_INTERVAL_MINUTES when CAPTURE_URLS is set).

You usually don't need this: server.py collects live data and history on its own. Use it for a one-off pull,
for heavy history (--since 2013-04-01 --history gdelt), or on a machine that only collects.
Idempotent: re-running replaces events it has seen.
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import region
import store
from sources.common import Partial, dedup, get
from sources.conflict import fetch_acled, fetch_ucdp
from sources.gdelt import fetch_gdelt, fetch_gdelt_days
from sources.hazards import GVP_FEED, fetch_alerthub, fetch_emsc, fetch_eonet, fetch_firms, fetch_gdacs, fetch_usgs, parse_gvp_rss
from sources.news import (ARTICLES_PER_PULL, fetch_google_news, fetch_news_feeds, placed_by_article, read_leads,
                          wants_article)
from sources.social import (FACEBOOK_PAGES, INSTAGRAM_ACCOUNTS, REDDIT_SUBS, TELEGRAM_CHANNELS, fetch_bluesky, fetch_facebook, fetch_instagram,
                            fetch_instagram_embeds, fetch_mastodon, fetch_page_feeds, fetch_reddit, fetch_reddit_index, fetch_telegram, parse_capture,
                            x_page_replies)

ROOT = os.path.dirname(os.path.abspath(__file__))

HISTORY = {  # source -> pull of one past window [start, end)
    "usgs": lambda s, e, mag: fetch_usgs(s, e, mag),
    "eonet": lambda s, e, mag: fetch_eonet(s, e),
    "google-news": lambda s, e, mag: fetch_google_news(f"after:{s:%Y-%m-%d} before:{e:%Y-%m-%d}"),
    "gdelt": lambda s, e, mag: fetch_gdelt_days(s, e),
    "acled": lambda s, e, mag: fetch_acled(os.environ["ACLED_EMAIL"], os.environ["ACLED_PASSWORD"], s, e),
}


def load_env(path):
    """KEY=value lines of a .env file into os.environ (as .env.example says). Variables already set win."""
    try:
        with open(path, encoding="utf-8-sig") as f:  # -sig: Notepad and PowerShell may save a BOM, which hid the first key
            for line in f:
                key, sep, value = line.strip().partition("=")
                if sep and not key.startswith("#"):
                    os.environ.setdefault(key.strip(), value.strip().strip("'\""))
    except FileNotFoundError:
        pass


load_env(os.path.join(ROOT, ".env"))


# Other ways to what is already read without keys: used when set, not listed as off when not
SPARE = {"acled", "facebook-feeds", "instagram-feeds", "instagram-api", "reddit"}


def live_jobs(days, gdelt_hours, min_mag):
    """(jobs, skipped): name -> fetch for every live source, and name -> why it is off. Slowest last."""
    env = os.environ.get

    def listed(var, default):
        """The names in a comma-separated setting, else the built-in list."""
        return env(var).split(",") if env(var) else default
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    jobs = {
        "usgs": lambda: fetch_usgs(start, end, min_mag),
        "emsc": lambda: fetch_emsc(start, end, min_mag),
        "eonet": lambda: fetch_eonet(start, end),
        "alerthub": fetch_alerthub,
        "gvp": lambda: list(parse_gvp_rss(get(GVP_FEED))),
        "firms": lambda: fetch_firms(days),
        "gdacs": fetch_gdacs,
        "ucdp": fetch_ucdp,
        "news-feeds": fetch_news_feeds,
        "google-news": lambda: fetch_google_news(f"when:{min(days, 7)}d", top=True),
        "mastodon": fetch_mastodon,
        # an hour back: each 5-minute pull overlaps the last (the upsert merges repeats); up to 100 posts per word
        "bluesky": lambda: fetch_bluesky(end - timedelta(hours=1), env("BSKY_HANDLE"), env("BSKY_APP_PASSWORD")),
        "telegram": lambda: fetch_telegram(listed("TELEGRAM_CHANNELS", TELEGRAM_CHANNELS)),
        "facebook": lambda: fetch_facebook(listed("FACEBOOK_PAGES", FACEBOOK_PAGES)),
        "instagram": lambda: fetch_instagram_embeds(listed("INSTAGRAM_PAGES", INSTAGRAM_ACCOUNTS)),
        "reddit": lambda: fetch_reddit_index(listed("REDDIT_SUBS", REDDIT_SUBS)),
        "gdelt": lambda: fetch_gdelt(gdelt_hours),
    }
    optional = {  # job -> (env vars it needs, job)
        # with keys, Reddit's own search takes the place of the Google News one above
        "reddit": (("REDDIT_CLIENT_ID", "REDDIT_SECRET"), lambda: fetch_reddit(env("REDDIT_CLIENT_ID"), env("REDDIT_SECRET"))),
        "facebook-feeds": (("FACEBOOK_FEEDS",), lambda: fetch_page_feeds("facebook", env("FACEBOOK_FEEDS").split(","))),
        "instagram-feeds": (("INSTAGRAM_FEEDS",), lambda: fetch_page_feeds("instagram", env("INSTAGRAM_FEEDS").split(","))),
        "instagram-api": (("IG_USER_ID", "IG_TOKEN", "INSTAGRAM_ACCOUNTS"),
                          lambda: fetch_instagram(env("IG_USER_ID"), env("IG_TOKEN"), env("INSTAGRAM_ACCOUNTS").split(","))),
        # ACLED publishes weekly: always ask for the last 30 days
        "acled": (("ACLED_EMAIL", "ACLED_PASSWORD"),
                  lambda: fetch_acled(env("ACLED_EMAIL"), env("ACLED_PASSWORD"), end - timedelta(days=max(days, 30)), end)),
        # your own Google News searches, stored and grouped with the google-news headlines
        "search": (("SEARCH_QUERIES",), lambda: fetch_google_news("when:1d", queries=env("SEARCH_QUERIES").split(","))),
    }
    skipped = {}
    for name, (needs, job) in optional.items():
        if all(env(v) for v in needs):
            jobs[name] = job
        elif name not in SPARE:
            skipped[name] = f"off: set {' and '.join(needs)}"
    return jobs, skipped


def with_articles(con, rows):
    """The rows, those whose feed names no place read from their article (once each: store.articles keeps what was read)."""
    ask = {r["url"] for r in rows if wants_article(r)}
    if not ask:
        return rows
    leads = store.article_leads(con, ask)
    new = read_leads([u for u in ask if u not in leads][:ARTICLES_PER_PULL])
    store.save_leads(con, new)
    leads |= new
    return [placed_by_article(r, leads.get(r["url"])) if wants_article(r) else r for r in rows]


def pull(con, label, job, report=None):
    """Run one fetch and store it. Returns (rows, error); one broken feed must not stop the others. Both are set when
    only part of it arrived (common.Partial).
    report(label, state, rows, error, delay_min) is told before and after, for the server's Sources tab."""
    if report:
        report(label, "running")
    err = None
    try:
        try:
            fetched = job()
        except Partial as e:
            fetched, err = e.rows, str(e)
        rows, seen = [r for r in with_articles(con, fetched) if region.keep(r["lat"], r["lng"])], store.stamp()  # only the region's reports
        n = store.upsert(con, rows, seen)
        # feeds repeat their newest items on every pull: the count fetched stays alike, the new rows say what changed
        new = con.execute("SELECT COUNT(*) FROM events WHERE seen_at = ?", (seen,)).fetchone()[0]
        print(f"{label}: {n} events, {new} new" + (f", INCOMPLETE: {err}" if err else ""), flush=True)
        if report:
            report(label, "failed" if err else "ok", n, err, store.delay_min(con, seen, {r["source"] for r in rows}), new=new)
        return n, err
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        print(f"{label}: FAILED {err}", file=sys.stderr, flush=True)
        if report:
            report(label, "failed", None, err)
        return None, err


def read_captures(folder):
    """Posts in the replies examples/capture_json.py saved in folder. Each <name>.meta.json names its reply's URL, which
    picks the site's parser (sources.social.parse_capture). An unreadable file is reported and skipped."""
    rows = []
    for meta_path in sorted(Path(folder).glob("*.meta.json")):
        try:
            meta = json.loads(meta_path.read_bytes())
            payload = json.loads((meta_path.parent / Path(meta["file"]).name).read_bytes())  # .name: stay inside folder
            rows += parse_capture(meta["url"], payload)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print(f"captures: skipped {meta_path.name}: {type(e).__name__}: {e}", file=sys.stderr)
    return dedup(rows)


# AUTH: the logged-in profile every capture uses unless cdp_url is set
PROFILE_DIR = os.path.join(ROOT, ".playwright-profile")  # as examples/capture_json.py: log in there once with --login
# shortcut: every reply whose URL has "graphql" is captured (X, Instagram and Facebook feeds all load through one);
# the rest (inbox, ads) parse to nothing and are deleted with the others. Narrow it if captures get slow.
CAPTURE_MATCH = ["graphql"]


def run_social_captures(targets, profile_dir=PROFILE_DIR, cdp_url=None, max_scrolls=5, report=None):
    """Open each URL (e.g. an X, Instagram or Facebook search for "baha"), scroll it, and store the posts in the JSON its
    page loads (read_captures). The browser is your logged-in profile_dir, headless, or your own running Chrome at
    cdp_url. The captured files go in a temporary folder that is deleted afterwards. Returns (rows, error) as pull does;
    raises if the browser cannot start or no page could be read (e.g. logged out). Needs Playwright
    (requirements-playwright.txt): only this function does."""
    import asyncio
    import tempfile
    from contextlib import AsyncExitStack

    from core.browser import cdp_page, get_or_create_page, persistent_browser_context
    from core.interceptor import BODY_TIMEOUT_S, JsonResponseInterceptor
    from core.scroller import scroll_until_idle

    async def capture(folder):
        errors = []
        async with AsyncExitStack() as stack:
            # AUTH: both branches can carry a login: cdp_page the user's own Chrome, the other the saved profile
            if cdp_url:
                page = await stack.enter_async_context(cdp_page(cdp_url))
            else:
                page = await get_or_create_page(
                    await stack.enter_async_context(persistent_browser_context(profile_dir, headless=True)))
            interceptor = JsonResponseInterceptor(CAPTURE_MATCH, folder).attach(page)
            try:
                for i, url in enumerate(targets):
                    try:
                        page_reply = await page.goto(url, wait_until="load")
                        if page_reply and page_reply.status >= 400:  # X answers 403 and Facebook 404 when logged out
                            raise RuntimeError(f"HTTP Error {page_reply.status} (logged out?)")
                        # long steps: X asks for a search's next posts only some 5,000 px down
                        await scroll_until_idle(page, interceptor, max_scrolls=max_scrolls, min_step=2000, max_step=3000,
                                                count=lambda: len(read_captures(folder)))
                        if re.search("/(login|onboarding)", page.url):
                            raise RuntimeError("unauthorized: the site asks for a login")
                        html = await asyncio.wait_for(page_reply.text(), BODY_TIMEOUT_S) if page_reply else ""
                        for j, reply in enumerate(x_page_replies(html)):
                            name = f"page_{i}_{j}"
                            Path(folder, f"{name}.json").write_text(json.dumps(reply), encoding="utf-8")
                            Path(folder, f"{name}.meta.json").write_text(json.dumps({"url": url, "file": f"{name}.json"}), encoding="utf-8")
                    except Exception as e:  # one dead or slow URL must not lose the others' captures
                        errors.append(f"{url}: {type(e).__name__}: {e}")
                        print(f"captures: skipped {errors[-1]}", file=sys.stderr, flush=True)
            finally:
                await interceptor.detach()
        if errors and len(errors) == len(targets):
            raise RuntimeError("; ".join(errors))

    if report:
        report("captures", "running")
    with tempfile.TemporaryDirectory(prefix="heatmap-capture-") as folder:
        asyncio.run(capture(folder))
        con = store.connect()
        try:
            return pull(con, "captures", lambda: read_captures(folder), report)
        finally:
            con.close()


def months(since, until):
    """Calendar-month windows from until back to since, newest first: a stopped backfill still has the recent years."""
    start = datetime(until.year, until.month, 1, tzinfo=timezone.utc)
    end = until
    while end > since:
        yield max(start, since), end
        end, start = start, (start - timedelta(days=1)).replace(day=1)


def history_jobs(con, since, names):
    """(name, start, end) for every month from now back to since that is not stored yet, newest first.
    Whole months only: a fetched month is marked covered, so a half month would leave its first days missing for good."""
    since = since.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    done = store.covered(con)
    return [(n, s, e) for s, e in months(since, datetime.now(timezone.utc)) for n in names if (n, f"{s:%Y-%m}") not in done]


def fetch_month(con, name, s, e, min_mag, report=None):
    """Pull one month of one history source; a complete month is recorded so it is never fetched again."""
    _, err = pull(con, f"{name} {s:%Y-%m}", lambda: HISTORY[name](s, e, min_mag), report)
    if err is None and e < datetime.now(timezone.utc) - timedelta(days=2):  # the current month keeps growing
        store.mark_covered(con, name, f"{s:%Y-%m}")
    return err


def backfill(since, names, min_mag):
    """Store history month by month, skipping months already stored. Returns True if any month failed."""
    bad = [n for n in names if n not in HISTORY]
    if bad:
        sys.exit(f"--history: unknown {bad}, pick from {list(HISTORY)}")
    con = store.connect()
    failed = [fetch_month(con, n, s, e, min_mag) for n, s, e in history_jobs(con, since, names)]
    con.close()
    return any(failed)


def run(days, gdelt_hours, min_mag):
    """One pull of every feed into the store. Returns True if any feed failed."""
    jobs, skipped = live_jobs(days, gdelt_hours, min_mag)
    for name, why in skipped.items():
        print(f"{name}: {why}")
    con = store.connect()
    failed = [pull(con, name, job)[1] for name, job in jobs.items()]
    con.close()
    return any(failed)


def main():
    sys.stdout.reconfigure(errors="replace")  # feed text in error messages must not crash a Windows console
    sys.stderr.reconfigure(errors="replace")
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
                    help="sources for --since (default usgs,eonet,google-news). Heavy extra: gdelt (news events from "
                         "2013-04, ~10 MB download per day). acled needs ACLED_EMAIL and ACLED_PASSWORD")
    ap.add_argument("--captures", metavar="DIR",
                    help="only store the posts in replies captured by examples/capture_json.py in DIR (e.g. raw_capture), "
                         "then exit. Re-running on the same files is harmless")
    a = ap.parse_args()
    if a.captures:
        con = store.connect()
        err = pull(con, "captures", lambda: read_captures(a.captures))[1]
        con.close()
        sys.exit(1 if err else 0)
    failed = backfill(a.since, a.history.split(","), a.min_mag) if a.since else False
    failed = run(a.days, a.gdelt_hours, a.min_mag) or failed
    while a.every:  # live mode: short windows, the upserts make repeats harmless
        time.sleep(a.every * 60)
        print(f"--- {datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} UTC")
        run(1, int(a.every // 60) + 1, a.min_mag)  # GDELT has one file per 15 minutes: cover the whole pause
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
