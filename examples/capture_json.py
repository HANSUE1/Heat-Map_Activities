"""Minimal end-to-end use of core.browser + core.interceptor + core.scroller.

    pip install -r requirements-playwright.txt
    python -m playwright install chromium        # once
    python examples/capture_json.py https://example.com --match api --match data

After load it scrolls until 3 scrolls in a row capture no new matching JSON
(or --max-scrolls is reached), so infinite-scroll feeds get paged through.

First run opens a headed browser on the persistent profile: log in by hand if
the site needs it, then later runs (even --headless) reuse that session.

Or use a browser you already run and are logged in to: start Chrome with
`--remote-debugging-port=9222 --user-data-dir=<some dir>` and pass
`--cdp-url http://localhost:9222`. The capture runs in a new tab, which is closed
at the end; your browser and its other tabs stay open.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from contextlib import AsyncExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # repo root, so `core` imports when run as a script

from core.browser import cdp_page, get_or_create_page, persistent_browser_context
from core.interceptor import JsonResponseInterceptor
from core.scroller import scroll_until_idle


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url")
    ap.add_argument("--match", action="append", required=True, help="URL substring to capture (repeatable)")
    # AUTH: --profile, --cdp-url and --login exist to capture from a logged-in session
    # fixed to the repo root, not the current folder: run from anywhere, it reopens the same logged-in profile.
    # .playwright-profile/ is gitignored (it holds session cookies); a different --profile dir inside the repo is not.
    ap.add_argument("--profile", "--profile-dir", dest="profile_dir", default=str(ROOT / ".playwright-profile"),
                    help="browser profile dir that keeps logins between runs (default: %(default)s)")
    ap.add_argument("--output-dir", default="raw_capture")
    ap.add_argument("--proxy", help="e.g. http://127.0.0.1:8080")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--max-scrolls", type=int, default=25, help="hard cap on scroll steps")
    ap.add_argument("--cdp-url", help="use an already-running Chrome instead, e.g. http://localhost:9222 "
                    "(--profile is then ignored)")
    ap.add_argument("--login", action="store_true", help="pause after opening the page so you can log in by hand; click Resume in the Playwright Inspector to go on")
    args = ap.parse_args()
    if args.max_scrolls < 1:
        ap.error("--max-scrolls must be >= 1")
    if args.login and args.headless:
        ap.error("--login needs a visible browser window: drop --headless")
    if args.cdp_url and (args.headless or args.proxy):
        ap.error("--headless and --proxy are set when a browser starts; with --cdp-url it is already running")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    proxy = {"server": args.proxy} if args.proxy else None

    async with AsyncExitStack() as stack:
        if args.cdp_url:
            page = await stack.enter_async_context(cdp_page(args.cdp_url))
        else:
            ctx = await stack.enter_async_context(
                persistent_browser_context(args.profile_dir, proxy=proxy, headless=args.headless))
            page = await get_or_create_page(ctx)
        interceptor = JsonResponseInterceptor(args.match, args.output_dir)
        if not args.login:
            interceptor.attach(page)
        try:
            await page.goto(args.url, wait_until="load")
            if args.login:
                # attached only after login, so login traffic (tokens, account JSON) stays out of raw_capture/
                print("Log in inside the browser window (navigate as needed), then click Resume in the Playwright Inspector to start capturing...")
                await page.pause()  # opens the Inspector; headed only, which --login already requires
                interceptor.attach(page)
            scrolls = await scroll_until_idle(page, interceptor, max_scrolls=args.max_scrolls)
            print(f"scrolled {scrolls} time(s)")
        finally:
            saved = await interceptor.detach()
    print(f"captured {len(saved)} JSON response(s) to {args.output_dir}/")
    for p in saved:
        print(" ", p)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
