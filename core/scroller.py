"""Scroll a page until it stops loading new data.

Infinite-scroll feeds fetch the next batch when you near the bottom. This scrolls
in random-sized steps with random pauses and stops once `idle_limit` scrolls in a
row produce no network response at all.

Any response counts (images, analytics, JSON alike), not only captured JSON: a
page that polls in the background never goes idle, which is why `max_scrolls`
is a hard cap.
"""
from __future__ import annotations

import asyncio
import logging
import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import Page, Response

logger = logging.getLogger(__name__)


async def scroll_until_idle(
    page: Page,
    *,
    min_step: int = 400,
    max_step: int = 1200,
    min_wait: float = 0.8,
    max_wait: float = 2.0,
    idle_limit: int = 3,
    max_scrolls: int = 200,
) -> int:
    """Scroll down until `idle_limit` consecutive scrolls bring no new response.

    Each step scrolls `random.randint(min_step, max_step)` pixels, then sleeps
    `random.uniform(min_wait, max_wait)` seconds so responses triggered by the
    scroll have time to arrive. Returns the number of scrolls performed.
    """
    if not (0 < min_step <= max_step):
        raise ValueError(f"need 0 < min_step <= max_step, got {min_step}, {max_step}")
    if not (0 <= min_wait <= max_wait):
        raise ValueError(f"need 0 <= min_wait <= max_wait, got {min_wait}, {max_wait}")
    if idle_limit < 1 or max_scrolls < 1:
        raise ValueError("idle_limit and max_scrolls must be >= 1")

    seen = 0

    def on_response(_: Response) -> None:
        nonlocal seen
        seen += 1

    page.on("response", on_response)
    scrolls = idle = 0
    try:
        while scrolls < max_scrolls:
            before = seen
            await page.mouse.wheel(0, random.randint(min_step, max_step))
            scrolls += 1
            await asyncio.sleep(random.uniform(min_wait, max_wait))
            idle = idle + 1 if seen == before else 0
            if idle >= idle_limit:
                logger.info("no new responses for %d scrolls; stopping after %d", idle, scrolls)
                break
        else:
            logger.warning("hit max_scrolls=%d before the page went idle", max_scrolls)
    finally:
        page.remove_listener("response", on_response)
    return scrolls


__all__ = ["scroll_until_idle"]
