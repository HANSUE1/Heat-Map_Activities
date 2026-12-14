"""Minimal end-to-end use of core.browser + core.interceptor.

    pip install -r requirements-playwright.txt
    python -m playwright install chromium        # once
    python examples/capture_json.py https://example.com --match api --match data

First run opens a headed browser on the persistent profile: log in by hand if
the site needs it, then later runs (even --headless) reuse that session.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # repo root, so `core` imports when run as a script

from core.browser import get_or_create_page, persistent_browser_context
from core.interceptor import JsonResponseInterceptor


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url")
    ap.add_argument("--match", action="append", required=True, help="URL substring to capture (repeatable)")
    ap.add_argument("--profile-dir", default=".playwright-profile")
    ap.add_argument("--output-dir", default="raw_capture")
    ap.add_argument("--proxy", help="e.g. http://127.0.0.1:8080")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--wait-seconds", type=float, default=5.0, help="dwell after load so XHRs fire")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    proxy = {"server": args.proxy} if args.proxy else None

    async with persistent_browser_context(args.profile_dir, proxy=proxy, headless=args.headless) as ctx:
        page = await get_or_create_page(ctx)
        interceptor = JsonResponseInterceptor(args.match, args.output_dir).attach(page)
        try:
            await page.goto(args.url, wait_until="load")
            await page.wait_for_timeout(int(args.wait_seconds * 1000))
        finally:
            saved = await interceptor.detach()
    print(f"captured {len(saved)} JSON response(s) to {args.output_dir}/")
    for p in saved:
        print(" ", p)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
