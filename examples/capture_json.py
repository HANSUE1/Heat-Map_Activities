"""Minimal end-to-end use of core.browser + core.interceptor + core.scroller.

    pip install -r requirements-playwright.txt
    python -m playwright install chromium        # once
    python examples/capture_json.py https://example.com --match api --match data

After load it scrolls until 3 scrolls in a row capture no new matching JSON
(or --max-scrolls is reached), so infinite-scroll feeds get paged through.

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
from core.scroller import scroll_until_idle

START_BUTTON_ID = "__capture_start"
# Runs on every page load (add_init_script) and once on the current page (evaluate): login usually navigates
# (form -> redirect -> feed), which wipes anything injected only once. Appended to <html>, not <body>, so a
# single-page app that replaces <body> does not remove it.
START_BUTTON_JS = """(() => {
  if (window.top !== window) return;  // not inside iframes (ads, embedded login widgets)
  const add = () => {
    if (document.getElementById('%s')) return;
    const b = document.createElement('button');
    b.id = '%s';
    b.textContent = 'Start Capture';
    b.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483647;padding:10px 16px;' +
      'font:600 14px system-ui,sans-serif;color:#fff;background:#1a73e8;border:0;border-radius:6px;' +
      'box-shadow:0 2px 8px rgba(0,0,0,.3);cursor:pointer';
    b.onclick = () => { b.remove(); window.__captureStart(); };
    document.documentElement.appendChild(b);
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', add); else add();
})()""" % (START_BUTTON_ID, START_BUTTON_ID)


async def wait_for_start_click(page) -> None:
    """Show a floating Start Capture button in the page and return once it is clicked.

    Waits in the browser, not the terminal: on Windows, stdin reads EOF once Playwright has launched Chromium.
    Raises RuntimeError if the page is closed first.
    """
    started = asyncio.get_running_loop().create_future()

    def settle(exc=None):
        if not started.done():
            started.set_exception(exc) if exc else started.set_result(None)

    await page.expose_function("__captureStart", settle)
    page.on("close", lambda _: settle(RuntimeError("browser closed before Start Capture was clicked")))
    # shortcut: the init script stays registered, so any page load after the click shows the button again
    # (a second click does nothing), fix if a capture ever navigates between pages
    await page.add_init_script(START_BUTTON_JS)
    await page.evaluate(START_BUTTON_JS)
    print("Log in inside the browser window, then click Start Capture (bottom right) to start capturing...")
    await started


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("url")
    ap.add_argument("--match", action="append", required=True, help="URL substring to capture (repeatable)")
    ap.add_argument("--profile-dir", default=".playwright-profile")
    ap.add_argument("--output-dir", default="raw_capture")
    ap.add_argument("--proxy", help="e.g. http://127.0.0.1:8080")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--max-scrolls", type=int, default=25, help="hard cap on scroll steps")
    ap.add_argument("--login", action="store_true", help="pause after opening the page so you can log in by hand; click Start Capture in the browser to go on")
    args = ap.parse_args()
    if args.max_scrolls < 1:
        ap.error("--max-scrolls must be >= 1")
    if args.login and args.headless:
        ap.error("--login needs a visible browser window: drop --headless")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    proxy = {"server": args.proxy} if args.proxy else None

    async with persistent_browser_context(args.profile_dir, proxy=proxy, headless=args.headless) as ctx:
        page = await get_or_create_page(ctx)
        interceptor = JsonResponseInterceptor(args.match, args.output_dir)
        if not args.login:
            interceptor.attach(page)
        try:
            await page.goto(args.url, wait_until="load")
            if args.login:
                # attached only after login, so login traffic (tokens, account JSON) stays out of raw_capture/
                await wait_for_start_click(page)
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
