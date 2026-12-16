"""Persistent Playwright browser sessions.

`launch_persistent_context` keeps cookies/localStorage in a profile directory on
disk, so a login done once (headed) survives later runs. Two hard limits to know
before you build on this:

- One process per profile at a time. Chromium locks the profile dir; a second
  launch on the same dir (another script, a leftover browser) fails immediately.
- `async_playwright()` must stay alive for the whole session: it owns the driver
  process. Closing only the context leaves that process behind.

Usage:
    async with persistent_browser_context(profile_dir, proxy=proxy) as ctx:
        page = await get_or_create_page(ctx)
        await page.goto("https://example.com")
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, TypedDict

from playwright.async_api import BrowserContext, Page, async_playwright

logger = logging.getLogger(__name__)


class ProxyConfig(TypedDict, total=False):
    """Playwright proxy dict. `server` is required; the rest are optional."""

    server: str  # e.g. "http://127.0.0.1:8080" or "socks5://127.0.0.1:1080"
    username: str
    password: str
    bypass: str  # comma-separated hosts that skip the proxy, e.g. "localhost"


# AUTH: the profile on disk keeps logins between runs; a logged-out capture needs browser.launch() + new_context()
@asynccontextmanager
async def persistent_browser_context(
    profile_dir: str | Path,
    *,
    proxy: ProxyConfig | dict[str, str] | None = None,
    headless: bool = False,
    browser: str = "chromium",
    **launch_options: Any,
) -> AsyncIterator[BrowserContext]:
    """Yield a BrowserContext backed by a persistent profile directory.

    Args:
        profile_dir: Directory holding the browser profile (created if missing).
            Never point this at a dir inside the repo unless it is gitignored --
            it contains session cookies.
        proxy: Optional Playwright proxy dict (see ProxyConfig).
        headless: False by default so a first run can do a visible manual login;
            pass True for unattended runs once the profile is logged in.
        browser: "chromium", "firefox" or "webkit".
        **launch_options: Passed through to launch_persistent_context
            (e.g. `user_agent=...`, `viewport={...}`, `args=[...]`). Don't pass
            `headless` or `proxy` here too; they are explicit parameters.
    """
    if proxy is not None and not proxy.get("server"):
        raise ValueError("proxy config needs a 'server', e.g. {'server': 'http://127.0.0.1:8080'}")

    profile = Path(profile_dir)
    profile.mkdir(parents=True, exist_ok=True)

    launch_options["headless"] = headless
    if proxy is not None:
        launch_options["proxy"] = dict(proxy)

    async with async_playwright() as pw:
        browser_type = getattr(pw, browser, None)
        if browser_type is None:
            raise ValueError(f"unknown browser {browser!r}: expected 'chromium', 'firefox' or 'webkit'")
        try:
            context = await browser_type.launch_persistent_context(str(profile), **launch_options)
        except Exception:
            logger.error(
                "launch_persistent_context failed for %s -- is another browser "
                "already using this profile? Only one process may hold a profile.",
                profile,
            )
            raise
        try:
            yield context
        finally:
            await context.close()


# AUTH: opens its tab in the user's own browser, with that browser's logins
@asynccontextmanager
async def cdp_page(cdp_url: str) -> AsyncIterator[Page]:
    """Yield a new tab in a Chromium/Chrome the user already has running, reached over CDP.

    Start that browser with remote debugging on, e.g.
        chrome --remote-debugging-port=9222 --user-data-dir=C:\\chrome-debug
    (Chrome 136+ ignores the port on the default profile, hence --user-data-dir.)
    The tab opens in the browser's default context (browser.contexts[0]), so it shares
    that browser's logins. On exit only this tab is closed; the browser and its other
    tabs keep running.
    """
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(cdp_url)
        if not browser.contexts:
            raise RuntimeError(f"the browser at {cdp_url} has no default context to open a tab in")
        page = await browser.contexts[0].new_page()
        try:
            yield page
        finally:
            if not page.is_closed():
                await page.close()
        # No browser.close(): leaving async_playwright() only drops the connection; the user's browser stays open.


async def get_or_create_page(context: BrowserContext) -> Page:
    """Return the restored first page if the profile reopened one, else a new page.

    A persistent context from a previous run may restore old tabs (Chromium) or
    none (fresh profile, headless shell). Blindly calling new_page() leaks the
    restored tab every run.
    """
    if context.pages:
        return context.pages[0]
    return await context.new_page()


__all__ = ["ProxyConfig", "cdp_page", "get_or_create_page", "persistent_browser_context"]
