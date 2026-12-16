"""Tests for core/ (Playwright capture). Run with: python -m unittest -v

Unit tests use fakes and need no browser. The integration test launches real
Chromium headless against a local HTTP server and is skipped when Playwright
(or its browsers) is not installed, so `python -m unittest` stays stdlib-only.
"""
import asyncio
import importlib.util
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from core import interceptor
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
            page.emit_response(FakeResponse("https://x.test/api/guarded", b'for (;;);{"x": 1}', content_type="text/javascript"))
            page.emit_response(FakeResponse("https://x.test/api/lines", b'{"a": 1}\n{"b": 2}\n', content_type="text/plain"))
            page.emit_response(FakeResponse("https://x.test/api/app.js", b"window.a = 1;", content_type="application/x-javascript"))
            saved = await ic.detach()
            self.assertEqual(len(saved), 5)  # items x2, problem, guarded, lines; the script is not JSON
            self.assertEqual(len({p.name for p in saved}), 5)  # unique filenames
            metas = {m["url"]: m for m in (json.loads(f.read_text()) for f in (Path(d) / "raw").glob("*.meta.json"))}
            guarded = metas["https://x.test/api/guarded"]
            self.assertEqual((Path(d) / "raw" / guarded["file"]).read_bytes(), b'{"x": 1}')  # guard cut off
            self.assertEqual(guarded["guard_stripped"], "for (;;);")
            self.assertIsNone(metas["https://x.test/api/problem"]["guard_stripped"])
            lines = metas["https://x.test/api/lines"]
            self.assertEqual(json.loads((Path(d) / "raw" / lines["file"]).read_bytes()), [{"a": 1}, {"b": 2}])
            self.assertEqual(lines["ndjson_lines"], 2)
            self.assertIsNone(guarded["ndjson_lines"])
            self.assertEqual(saved[0].read_bytes(), PAYLOAD)
            meta = json.loads(Path(str(saved[0])[:-len(".json")] + ".meta.json").read_text())
            self.assertEqual(meta["status"], 200)
            self.assertEqual(meta["request_method"], "GET")
            self.assertIn("/api/items", meta["url"])
            self.assertNotIn("response", page.handlers)  # detach removed the listener

    async def test_a_body_that_never_arrives_is_skipped(self):
        hung = FakeResponse("https://x.test/api/hung")
        hung.body = asyncio.Event().wait  # as Playwright does when a redirect cuts the reply off
        with tempfile.TemporaryDirectory() as d, mock.patch.object(interceptor, "BODY_TIMEOUT_S", 0.05):
            page = FakePage()
            ic = JsonResponseInterceptor(["/api/"], d).attach(page)
            page.emit_response(hung)
            page.emit_response(FakeResponse("https://x.test/api/items"))
            saved = await asyncio.wait_for(ic.detach(), 5)
            self.assertEqual(len(saved), 1)

    async def test_flush_returns_when_a_save_has_just_finished(self):
        with tempfile.TemporaryDirectory() as d:
            ic = JsonResponseInterceptor(["/api/"], d)
            task = asyncio.create_task(asyncio.sleep(0))
            await task
            ic._tasks.add(task)
            task.add_done_callback(ic._tasks.discard)  # scheduled, not run yet
            self.assertEqual(await ic.flush(), [])  # without a yield in flush() this never returns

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

    async def test_slow_replies_do_not_end_the_scroll(self):
        from core import scroller

        tasks = []

        async def late():
            await asyncio.sleep(0.25)  # later than three fixed waits of 0.05 s
            self.page.emit_response(FakeResponse("https://x.test/api/feed"))

        async def wheel(dx, dy):
            if len(self.ic.saved) < 3 and all(t.done() for t in tasks):
                tasks.append(asyncio.create_task(late()))

        self.page.mouse = mock.Mock(wheel=wheel)
        with mock.patch.object(scroller, "POLL_S", 0.01):
            n = await scroller.scroll_until_idle(self.page, self.ic, min_wait=0.05, max_wait=0.05)
        self.assertEqual(len(self.ic.saved), 3)
        self.assertLess(n, 25)  # and it still stops

    async def test_json_without_new_items_counts_as_idle(self):
        from core.scroller import scroll_until_idle

        self.page.mouse = FakeMouse(self.page, loads=10**6)  # matching JSON on every scroll, as a polling API sends
        n = await scroll_until_idle(self.page, self.ic, min_wait=0, max_wait=0,
                                    count=lambda: min(len(self.ic.saved), 2))
        self.assertEqual(n, 2 + 3)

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
              fetch('/graphql').then(r=>r.text());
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
        elif self.path == "/graphql":
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"data": {"posts": []}}')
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
                        self.assertEqual(len(saved), 4, f"run {run}: 2x /api/data + /api/problem + /api/plain")
                    self.assertTrue(any(profile.iterdir()), "profile dir must persist on disk")
                bodies = sorted(p.read_bytes() for p in out.glob("*.json") if not p.name.endswith(".meta.json"))
                self.assertEqual(bodies.count(PAYLOAD), 4)  # 2 fetches x 2 runs, byte-for-byte
                self.assertEqual(len(list(out.glob("*.meta.json"))), 8)
        finally:
            server.shutdown()
            server.server_close()

    async def test_cdp_page_closes_only_its_own_tab(self):
        import socket

        from playwright.async_api import async_playwright

        from core.browser import cdp_page

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with socket.socket() as s:  # a free port for the debugging endpoint
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        cdp_url = f"http://127.0.0.1:{port}"
        try:
            async with async_playwright() as pw:  # stands in for the user's own running browser
                users = await pw.chromium.launch(headless=True, args=[f"--remote-debugging-port={port}"])
                try:
                    with tempfile.TemporaryDirectory() as d:
                        async with cdp_page(cdp_url) as page:
                            ic = JsonResponseInterceptor(["/api/"], d).attach(page)
                            await page.goto(f"http://127.0.0.1:{server.server_address[1]}/#cdp")
                            await page.wait_for_timeout(1000)
                            self.assertEqual(len(await ic.detach()), 4)  # capture works in the CDP tab
                    self.assertTrue(users.is_connected(), "the user's browser must stay open")
                    check = await pw.chromium.connect_over_cdp(cdp_url)
                    self.assertFalse([p for c in check.contexts for p in c.pages if p.url.endswith("/#cdp")])
                finally:
                    await users.close()
        finally:
            server.shutdown()
            server.server_close()


    async def test_run_social_captures_stores_posts_and_deletes_the_files(self):
        import os

        import ingest
        import store

        row = {"source": "x", "source_id": "1", "category": "disaster.flood", "event_time": "2026-12-08 12:00:00",
               "time_kind": "posted", "lat": 14.6, "lng": 120.98, "located": "point", "title": "Flood in Manila"}
        seen = []

        def parse(url, payload):  # stands in for the site parsers: the local server is no real site
            seen.append(url)
            return [row]

        real_read = ingest.read_captures
        folders = []

        def read(folder):
            folders.append(folder)
            return real_read(folder)

        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with tempfile.TemporaryDirectory() as d, mock.patch.object(store, "DB_PATH", os.path.join(d, "events.db")), \
                    mock.patch.object(ingest, "parse_capture", parse), mock.patch.object(ingest, "read_captures", read):
                # a sync helper (the server calls it from a thread): run it off this test's event loop
                n, err = await asyncio.to_thread(ingest.run_social_captures, [base + "/", "http://127.0.0.1:1/dead"],
                                                 os.path.join(d, "profile"), max_scrolls=1)
                self.assertEqual((n, err), (1, None))  # the dead URL was skipped, not fatal
                with self.assertRaisesRegex(RuntimeError, "HTTP Error 404.*ERR_"):  # no page read: a failure, not "0 events"
                    await asyncio.to_thread(ingest.run_social_captures, [base + "/gone", "http://127.0.0.1:1/dead"],
                                            os.path.join(d, "profile"), max_scrolls=1)
                self.assertEqual(set(seen), {base + "/graphql"})  # read after scrolls too, to count new posts
                self.assertFalse(os.path.exists(folders[0]), "captured files are deleted afterwards")
                con = store.connect()
                try:
                    self.assertEqual(con.execute("SELECT source, source_id FROM events").fetchall(), [("x", "1")])
                finally:
                    con.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
