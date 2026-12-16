"""Attach a `page.on('response')` listener that saves matching JSON responses raw.

Design choices that a naive `async def handler: path.write(await response.json())`
gets wrong:

- Response bodies are saved byte-for-byte (`response.body()`), never re-serialized
  from parsed JSON -- re-serialization loses key order, duplicate keys and number
  formatting, which is exactly what you want preserved in a raw capture. The one
  change: a leading `for (;;);` anti-hijacking guard (Facebook and others) is cut
  off so the file is plain JSON; the sidecar records that it was there.
- Many sites serve JSON as text/javascript, application/x-javascript or
  text/plain. Those types are accepted too, but since the same types also carry
  real scripts, such a body is kept only if it parses as JSON (or JSON lines).
  application/json and *+json bodies are saved even when they do not parse.
- Newline-delimited JSON (several documents, one per line, as GraphQL streams
  send) is saved as one JSON array of those documents, so every file parses with
  a single json.load. Each document keeps its exact bytes inside the array.
- The registered handler is synchronous and schedules the async save as a tracked
  task. Playwright does not await coroutine handlers reliably across versions, so
  an `async def` handler can be fire-and-forget with exceptions swallowed; here
  `flush()` / `detach()` await every pending save and log failures.
- Filenames carry UTC timestamp + a per-instance sequence number, captured
  synchronously in the handler. Two responses in the same microsecond (polling
  endpoints do this routinely) cannot overwrite each other.
- Bodies that are no longer available (navigation raced the response, redirect)
  raise from `response.body()`; those are logged and skipped, not crashed on and
  not silently dropped.

Each capture is two files: `<stamp>_<seq>_<status>_<slug>.json` (the body) and a
`.meta.json` sidecar (URL, status, content type, request method, capture time) so
the raw file stays usable without parsing headers out of a filename.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from collections.abc import Sequence

    from playwright.async_api import Page, Response

logger = logging.getLogger(__name__)


def _slug(url: str, limit: int = 60) -> str:
    path = urlparse(url).path.rstrip("/") or "/"
    slug = re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_")
    return (slug or "root")[:limit]


# shortcut: only `for (;;);` is cut; other guards such as Google's `)]}'` are not, add them here if a site needs it
GUARD = re.compile(rb"\A\s*for\s*\(\s*;\s*;\s*\)\s*;\s*")
# served with these types, a body may be JSON or a real script: kept only when it parses (_json_docs)
TEXT_TYPES = {"text/javascript", "application/x-javascript", "text/plain"}
# a reply cut off by a redirect (x.com -> x.com/home) never ends: without a limit, flush() would wait for it forever
BODY_TIMEOUT_S = 15


def _content_type(response: Response) -> str:
    return response.headers.get("content-type", "").split(";")[0].strip().lower()


def _json_docs(body: bytes) -> list[bytes]:
    """[body] for one JSON document; each line's bytes for newline-delimited JSON (2+ documents); [] if not JSON."""
    try:
        json.loads(body)
        return [body]
    except ValueError:
        pass
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    try:
        for line in lines:
            json.loads(line)
    except ValueError:
        return []
    return lines if len(lines) > 1 else []


def _write_atomic(final: Path, data: bytes) -> None:
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.with_name(final.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(final)


class JsonResponseInterceptor:
    """Save every JSON response whose URL contains any of `url_substrings`.

    Async context-manager friendly:
        interceptor = JsonResponseInterceptor(["/api/", "graphql"])
        interceptor.attach(page)
        ... navigate ...
        await interceptor.detach()   # removes listener, awaits pending saves
    """

    def __init__(
        self,
        url_substrings: Sequence[str],
        output_dir: str | Path = "raw_capture",
        *,
        require_json_content_type: bool = True,
    ) -> None:
        if not url_substrings:
            raise ValueError("url_substrings is empty: that would capture nothing, silently")
        self._needles = tuple(s.lower() for s in url_substrings if s)
        if not self._needles:
            raise ValueError("url_substrings contains only empty strings")
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._require_json = require_json_content_type
        self._seq = itertools.count(1)
        self._tasks: set[asyncio.Task[Path | None]] = set()
        self._page: Page | None = None
        self.saved: list[Path] = []
        # Bind once: `self._on_response` is a NEW bound-method object on every
        # access, and remove_listener must get the identical object `on` got.
        self._handler = self._on_response

    # -- matching ---------------------------------------------------------
    def _matches(self, response: Response) -> bool:
        url = response.url.lower()
        if not any(n in url for n in self._needles):
            return False
        if self._require_json:
            ctype = _content_type(response)
            if ctype != "application/json" and not ctype.endswith("+json") and ctype not in TEXT_TYPES:
                return False
        return True

    # -- wiring -----------------------------------------------------------
    @property
    def page(self) -> Page | None:
        """The page this interceptor is attached to, or None when detached."""
        return self._page

    def attach(self, page: Page) -> JsonResponseInterceptor:
        if self._page is not None:
            raise RuntimeError("already attached; call detach() first")
        self._page = page
        page.on("response", self._handler)
        logger.info("capturing JSON matching %s -> %s", list(self._needles), self.output_dir)
        return self

    async def detach(self) -> list[Path]:
        if self._page is not None:
            self._page.remove_listener("response", self._handler)
            self._page = None
        return await self.flush()

    async def flush(self) -> list[Path]:
        """Await every in-flight save. Returns the paths saved so far."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)
            await asyncio.sleep(0)  # gather() on finished tasks may not yield: let their discard callbacks run
        return list(self.saved)

    # -- handler ----------------------------------------------------------
    def _on_response(self, response: Response) -> None:
        # Sync handler on purpose (see module docstring): stamp + sequence are
        # taken here, before any await, so ordering/uniqueness hold even if the
        # save tasks complete out of order.
        try:
            if not self._matches(response):
                return
            seq = next(self._seq)
            stamp = datetime.now(timezone.utc)  # noqa: UP017 -- timezone.utc, not datetime.UTC: project supports 3.10
        except Exception:
            logger.exception("response handler failed for %s", getattr(response, "url", "?"))
            return
        task = asyncio.get_running_loop().create_task(self._save(response, seq, stamp))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _save(self, response: Response, seq: int, stamp: datetime) -> Path | None:
        try:
            body = await asyncio.wait_for(response.body(), BODY_TIMEOUT_S)
        except Exception as e:  # noqa: BLE001 -- body gone: navigated away, redirect, failed request; log + skip, never crash the page's other handlers
            logger.warning("skipping %s %s: body unavailable (%s: %s)", response.status, response.url, type(e).__name__, e)
            return None
        guard = GUARD.match(body)
        if guard:
            body = body[guard.end():]
        if not body.strip():
            logger.warning("skipping %s %s: empty body", response.status, response.url)
            return None
        docs = await asyncio.to_thread(_json_docs, body)  # a feed page can be megabytes: parse off the event loop
        if not docs and self._require_json and _content_type(response) in TEXT_TYPES:
            logger.info("skipping %s %s: %s body is not JSON", response.status, response.url, _content_type(response))
            return None
        if len(docs) > 1:
            body = b"[" + b",".join(docs) + b"]"  # each line already parsed as JSON, so the array is valid JSON

        stem = f"{stamp.strftime('%Y%m%dT%H%M%S_%f')}Z_{seq:04d}_{response.status}_{_slug(response.url)}"
        target = self.output_dir / f"{stem}.json"
        meta = {
            "captured_at": stamp.isoformat(),
            "url": response.url,
            "status": response.status,
            "content_type": response.headers.get("content-type"),
            "request_method": response.request.method,
            "file": target.name,
            "guard_stripped": guard.group().decode().strip() if guard else None,
            "ndjson_lines": len(docs) if len(docs) > 1 else None,  # set when the body was JSON lines, saved as an array
        }
        try:
            await asyncio.to_thread(_write_atomic, target, body)
            await asyncio.to_thread(
                _write_atomic,
                self.output_dir / f"{stem}.meta.json",
                (json.dumps(meta, indent=2) + "\n").encode(),
            )
        except Exception:
            logger.exception("failed to save capture for %s", response.url)
            return None
        self.saved.append(target)
        logger.info("saved %s -> %s (%d bytes)", response.url, target.name, len(body))
        return target


__all__ = ["JsonResponseInterceptor"]
