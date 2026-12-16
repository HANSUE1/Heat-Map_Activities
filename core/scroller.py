"""Scroll a page until it stops loading new data.

Infinite-scroll feeds fetch the next batch when you near the bottom. This scrolls
in random-sized steps with random pauses and stops once `idle_limit` scrolls in a
row bring no new JSON capture from the given JsonResponseInterceptor (or, with
`count`, no new item in those captures).

A scroll that brings nothing doubles the time the next ones may wait for a reply,
up to 4 x max_wait, so a slow page is not taken for a finished one. The wait ends
as soon as something new arrives, so a fast page is not slowed down.

Only captures count: images, CSS, analytics and any other response the
interceptor's URL/content-type filter rejects never reset the idle counter.
`max_scrolls` is still a hard cap, for feeds whose matching API keeps polling.
"""
from __future__ import annotations

import asyncio
import logging
import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from playwright.async_api import Page

    from core.interceptor import JsonResponseInterceptor

logger = logging.getLogger(__name__)

POLL_S = 0.25


async def scroll_until_idle(
    page: Page,
    interceptor: JsonResponseInterceptor,
    *,
    min_step: int = 400,
    max_step: int = 1200,
    min_wait: float = 0.8,
    max_wait: float = 2.0,
    idle_limit: int = 3,
    max_scrolls: int = 25,
    count: Callable[[], int] | None = None,
) -> int:
    """Scroll down until `idle_limit` consecutive scrolls capture no new JSON.

    `interceptor` must already be attached to `page`. Each step scrolls
    `random.randint(min_step, max_step)` pixels, sleeps
    `random.uniform(min_wait, max_wait)` seconds, then keeps checking for new
    captures until one arrives or the current wait limit (see above) is up.
    `count` returns how many items the captures hold so far; with it, only a
    higher count is new, not any matching JSON. It runs in a thread, and only
    when a file was added. Returns the number of scrolls performed.
    """
    if not (0 < min_step <= max_step):
        raise ValueError(f"need 0 < min_step <= max_step, got {min_step}, {max_step}")
    if not (0 <= min_wait <= max_wait):
        raise ValueError(f"need 0 <= min_wait <= max_wait, got {min_wait}, {max_wait}")
    if idle_limit < 1 or max_scrolls < 1:
        raise ValueError("idle_limit and max_scrolls must be >= 1")
    # Unattached, nothing is ever captured: it would stop after idle_limit scrolls and look like an empty feed.
    if interceptor.page is not page:
        raise ValueError("interceptor is not attached to this page; call interceptor.attach(page) first")

    files = len(await interceptor.flush())
    items = await asyncio.to_thread(count) if count else 0

    async def new_data() -> bool:
        nonlocal files, items
        before_files, files = files, len(await interceptor.flush())
        if files == before_files or count is None:
            return files > before_files
        before_items, items = items, await asyncio.to_thread(count)
        return items > before_items

    scrolls = idle = 0
    limit = max_wait
    while scrolls < max_scrolls:
        await page.mouse.wheel(0, random.randint(min_step, max_step))
        scrolls += 1
        waited = random.uniform(min_wait, max_wait)
        await asyncio.sleep(waited)
        while not (new := await new_data()) and waited < limit:
            await asyncio.sleep(POLL_S)
            waited += POLL_S
        if new:
            idle = 0  # limit stays raised: a page that was slow once is likely slow again
            continue
        idle += 1
        limit = min(limit * 2, max_wait * 4)
        if idle >= idle_limit:
            logger.info("nothing new captured for %d scrolls; stopping after %d", idle, scrolls)
            break
    else:
        logger.warning("hit max_scrolls=%d before the feed went idle", max_scrolls)
    return scrolls


__all__ = ["scroll_until_idle"]
