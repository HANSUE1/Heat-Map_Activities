"""Tests for core/ (Playwright capture). Run with: python -m unittest -v

Unit tests use fakes and need no browser. The integration test launches real
Chromium headless against a local HTTP server and is skipped when Playwright
(or its browsers) is not installed, so `python -m unittest` stays stdlib-only.
"""
import importlib.util
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from core.interceptor import JsonResponseInterceptor

PAYLOAD = b'{ "b": 1,  "a": [1, 2] }'  # odd spacing/order: proves byte-for-byte saving


class FakeRequest:
    method = "GET"


class FakeResponse:
    def __init__(self, url, body=PAYLOAD, *, status=200, content_type="application/json; charset=utf-8", fail_body=False):
        self.url, self.status, self.request = url, status, FakeRequest()
        self.headers = {"content-type": content_type}
        self._body, self._fail = body, fail_body

    async def body(self):
        if self._fail:
            raise RuntimeError("Response body is not available")
        return self._body


class FakePage:
    def __init__(self):
        self.handlers = {}

    def on(self, event, handler):
        self.handlers[event] = handler

    def remove_listener(self, event, handler):
        assert self.handlers.get(event) is handler
        del self.handlers[event]

    def emit_response(self, response):
        self.handlers["response"](response)


class InterceptorUnit(unittest.IsolatedAsyncioTestCase):
    async def test_saves_matching_json_byte_for_byte_with_sidecar(self):
        with tempfile.TemporaryDirectory() as d:
            page = FakePage()
            ic = JsonResponseInterceptor(["/api/"], Path(d) / "raw").attach(page)
            page.emit_response(FakeResponse("https://x.test/api/items?page=2"))
            page.emit_response(FakeResponse("https://x.test/api/items?page=2"))  # same URL: must not overwrite
            page.emit_response(FakeResponse("https://x.test/page"))  # no substring match
            page.emit_response(FakeResponse("https://x.test/api/html", content_type="text/html"))  # not JSON
            page.emit_response(FakeResponse("https://x.test/api/gone", fail_body=True))  # body unavailable
            page.emit_response(FakeResponse("https://x.test/api/problem", content_type="application/problem+json"))
            saved = await ic.detach()
            self.assertEqual(len(saved), 3)
            self.assertEqual(len({p.name for p in saved}), 3)  # unique filenames
            self.assertEqual(saved[0].read_bytes(), PAYLOAD)
            meta = json.loads(Path(str(saved[0])[:-len(".json")] + ".meta.json").read_text())
            self.assertEqual(meta["status"], 200)
            self.assertEqual(meta["request_method"], "GET")
            self.assertIn("/api/items", meta["url"])
            self.assertNotIn("response", page.handlers)  # detach removed the listener

    async def test_empty_match_list_is_an_error_not_silent_noop(self):
        with self.assertRaises(ValueError):
            JsonResponseInterceptor([])


class FakeMouse:
    def __init__(self, page, loads):
        self.page, self.loads, self.deltas = page, loads, []

    async def wheel(self, dx, dy):
        self.deltas.append(dy)
        # every scroll loads noise the interceptor rejects; only the first `loads` also load feed JSON
        self.page.emit_response(FakeResponse("https://x.test/api/img.png", content_type="image/png"))
        self.page.emit_response(FakeResponse("https://analytics.test/collect"))
        if len(self.deltas) <= self.loads:
            self.page.emit_response(FakeResponse("https://x.test/api/feed"))


class ScrollerUnit(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.page = FakePage()
        self.ic = JsonResponseInterceptor(["/api/"], self._tmp.name).attach(self.page)

    async def asyncTearDown(self):
        await self.ic.detach()
        self._tmp.cleanup()

    async def test_only_matching_json_resets_idle_counter(self):
        from core.scroller import scroll_until_idle

        self.page.mouse = FakeMouse(self.page, loads=4)
        n = await scroll_until_idle(self.page, self.ic, min_step=100, max_step=300, min_wait=0, max_wait=0)
        self.assertEqual(n, 4 + 3)  # image/analytics on scrolls 5-7 did not reset the counter
        self.assertEqual(len(self.ic.saved), 4)
        self.assertTrue(all(100 <= d <= 300 for d in self.page.mouse.deltas))

    async def test_max_scrolls_defaults_to_25(self):
        from core.scroller import scroll_until_idle

        self.page.mouse = FakeMouse(self.page, loads=10**6)
        self.assertEqual(await scroll_until_idle(self.page, self.ic, min_wait=0, max_wait=0), 25)
        self.assertEqual(await scroll_until_idle(self.page, self.ic, min_wait=0, max_wait=0, max_scrolls=5), 5)

    async def test_unattached_interceptor_is_an_error(self):
        from core.scroller import scroll_until_idle

        with self.assertRaises(ValueError):
            await scroll_until_idle(FakePage(), self.ic)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/":
            body = b"""<script>
              fetch('/api/data').then(r=>r.text());
              fetch('/api/data').then(r=>r.text());
              fetch('/api/problem').then(r=>r.text());
              fetch('/api/plain').then(r=>r.text());
              fetch('/other.json').then(r=>r.text());
            </script>"""
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/data":
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(PAYLOAD)
        elif self.path == "/api/problem":
            self.send_response(200); self.send_header("Content-Type", "application/problem+json"); self.end_headers()
            self.wfile.write(b'{"err": true}')
        elif self.path == "/api/plain":
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers()
            self.wfile.write(b'{"not": "json content type"}')
        elif self.path == "/other.json":
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"unmatched": true}')
        else:
            self.send_response(404); self.end_headers()


@unittest.skipUnless(importlib.util.find_spec("playwright"), "playwright not installed (`pip install -r requirements-playwright.txt`)")
class InterceptorIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_real_chromium_capture_and_profile_reuse(self):
        from core.browser import get_or_create_page, persistent_browser_context

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with tempfile.TemporaryDirectory() as d:
                profile, out = Path(d) / "profile", Path(d) / "raw_capture"
                for run in (1, 2):  # second run: proves the profile relaunches without lock errors
                    async with persistent_browser_context(profile, headless=True) as ctx:
                        page = await get_or_create_page(ctx)
                        ic = JsonResponseInterceptor(["/api/"], out).attach(page)
                        await page.goto(base + "/", wait_until="load")
                        # `load` does not wait for fetch() promises: give them time to fire
                        await page.wait_for_timeout(1000)
                        await ic.flush()
                        saved = await ic.detach()
                        self.assertEqual(len(saved), 3, f"run {run}: 2x /api/data + 1x /api/problem")
                    self.assertTrue(any(profile.iterdir()), "profile dir must persist on disk")
                bodies = sorted(p.read_bytes() for p in out.glob("*.json") if not p.name.endswith(".meta.json"))
                self.assertEqual(bodies.count(PAYLOAD), 4)  # 2 fetches x 2 runs, byte-for-byte
                self.assertEqual(len(list(out.glob("*.meta.json"))), 6)
        finally:
            server.shutdown()
            server.server_close()

    async def test_login_start_button_survives_navigation_and_resumes_on_click(self):
        import asyncio

        from core.browser import get_or_create_page, persistent_browser_context
        from examples.capture_json import START_BUTTON_ID, wait_for_start_click

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with tempfile.TemporaryDirectory() as d:
                async with persistent_browser_context(Path(d) / "profile", headless=True) as ctx:
                    page = await get_or_create_page(ctx)
                    await page.goto(base + "/")
                    waiter = asyncio.create_task(wait_for_start_click(page))
                    await page.wait_for_selector("#" + START_BUTTON_ID)
                    await page.goto(base + "/")  # a login redirect: the button must come back on the new page
                    await page.wait_for_selector("#" + START_BUTTON_ID)
                    self.assertFalse(waiter.done())
                    await page.click("#" + START_BUTTON_ID)
                    await asyncio.wait_for(waiter, 5)
                    self.assertEqual(await page.locator("#" + START_BUTTON_ID).count(), 0)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
