"""Serve the map and the JSON API, and collect data in the background.
python server.py [port] [--no-collect]  ->  http://localhost:8000

GET /api/meta[?start=&end=]                    categories with counts (in the range, if given), first/last event time
GET /api/heatmap?start=&end=&categories=&evidence=&bbox=w,s,e,n&zoom=[&hours=]   [[lat, lng, count], ...]
GET /api/events  (same params)                 raw points, newest first, max 1000
    all three take q=words: only reports whose title, text or place holds every word
GET /api/status                                every feed's last pull, and history progress
GET /api/traffic/z/x/y                         road traffic now, one map tile: {level: [line, ...]} (sources/traffic.py)

With CAPTURE_URLS set (.env), a browser also scrolls those pages every CAPTURE_INTERVAL_MINUTES (ingest.run_social_captures).
"""
import json
import os
import re
import socket
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import ingest
import store
from collector import Collector
from sources import traffic

COLLECTOR = None  # set in main; None when started with --no-collect

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]"}  # the server listens on loopback only (see main)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=STATIC, **k)

    def _refused(self):
        # Any web page open in the browser can send requests here. One from another site (a hidden <img>) could queue a
        # century of history downloads; one through a rebound DNS name (Host: evil.example) could read the API. Refused.
        host = re.sub(r":\d+$", "", self.headers.get("Host") or "").lower()
        if host not in LOCAL_HOSTS or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self._json({"error": "forbidden: open the map from this machine"}, 403)
            return True
        return False

    def do_HEAD(self):
        if not self._refused():
            super().do_HEAD()

    def do_GET(self):
        if self._refused():
            return
        u = urlparse(self.path)
        if u.path == "/api/status":
            return self._json(COLLECTOR.status() if COLLECTOR else {"collecting": False})
        at = re.fullmatch(r"/api/traffic/(\d{1,2})/(\d{1,5})/(\d{1,5})", u.path)
        if at:
            return self._traffic(*map(int, at.groups()))
        route = {"/api/meta": None, "/api/heatmap": store.heatmap, "/api/events": store.events}
        if u.path not in route:
            return super().do_GET()
        qs = parse_qs(u.query)
        try:
            con = store.connect()
            try:
                fn = route[u.path]
                f = store.parse_filters(qs) if qs or fn else None
                body = store.meta(con, f) if fn is None else fn(con, f)
                if COLLECTOR and fn is store.heatmap:
                    COLLECTOR.request_history(f["start"])  # dates older than the live window: fetch them
            finally:
                con.close()
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:  # e.g. a locked or corrupt db: answer with JSON instead of dropping the connection
            self.log_error("%s: %s", type(e).__name__, e)
            return self._json({"error": f"server error: {type(e).__name__}"}, 500)
        self._json(body)

    def _traffic(self, z, x, y):
        status = 200
        try:
            body = traffic_tile(z, x, y)
        except traffic.Unavailable as e:
            status, body = 503, {"error": str(e)}
        except ValueError as e:  # no such tile, or an answer that is not a tile
            status, body = 400, {"error": str(e)}
        except Exception as e:
            self.log_error("%s: %s", type(e).__name__, e)
            status, body = 500, {"error": f"server error: {type(e).__name__}"}
        self._json(body, status)  # outside the try: a tile the browser cancelled (a zoom) is no server error

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")  # revalidate app.js/app.css, so an update shows on reload
        super().end_headers()

    def _json(self, obj, status=200):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def traffic_tile(z, x, y):
    """traffic.tile, with how it went shown among the sources."""
    try:
        roads = traffic.tile(z, x, y)
    except traffic.Unavailable as e:
        if COLLECTOR:
            COLLECTOR.report("tomtom", "failed" if os.environ.get("TOMTOM_API_KEY") else "off", None, str(e))
        raise
    if COLLECTOR:
        COLLECTOR.report("tomtom", "ok")
    return roads


def check_traffic():
    """Ask for central Manila once at start, so a missing or refused key shows before anyone turns the layer on."""
    try:
        traffic_tile(12, 3424, 1880)
        print("traffic: live (TomTom)", flush=True)
    except Exception as e:
        print(f"traffic: off, {e}", file=sys.stderr, flush=True)


def chrome_open(cdp_url):
    """Whether a browser listens at CAPTURE_CDP_URL."""
    at = urlparse(cdp_url)
    try:
        socket.create_connection((at.hostname, at.port or 80), timeout=2).close()
        return True
    except OSError:
        return False


def capture_loop(urls, cdp_url, every_min):
    """Scroll the CAPTURE_URLS pages and store their posts, every every_min minutes, forever (a daemon thread)."""
    while True:
        if cdp_url and not chrome_open(cdp_url):  # the user closed that Chrome: nothing failed, so nothing is listed
            print(f"captures: skipped, no Chrome is open at {cdp_url}", flush=True)
            with COLLECTOR.lock:
                COLLECTOR.sources.pop("captures", None)
            time.sleep(every_min * 60)
            continue
        try:
            ingest.run_social_captures(urls, cdp_url=cdp_url, report=COLLECTOR.report)
        except Exception as e:  # no Playwright, profile in use, browser gone: log it, show it, try again next time
            err = f"{type(e).__name__}: {e}"
            print(f"captures: FAILED {err}", file=sys.stderr, flush=True)
            COLLECTOR.report("captures", "failed", None, err)
        time.sleep(every_min * 60)


def start_captures():
    """Start capture_loop if CAPTURE_URLS is set and CAPTURE_INTERVAL_MINUTES (default 15) is not 0."""
    urls = [u.strip() for u in os.environ.get("CAPTURE_URLS", "").split(",") if u.strip()]
    if not urls:
        return
    try:
        every = float(os.environ.get("CAPTURE_INTERVAL_MINUTES") or 15)
    except ValueError:
        every = -1
    if not 0 <= every < float("inf"):  # "nan" and "inf" are floats too, and no time to sleep
        print(f"captures: off, CAPTURE_INTERVAL_MINUTES is not a number of minutes: {os.environ['CAPTURE_INTERVAL_MINUTES']!r}",
              file=sys.stderr, flush=True)
    elif every == 0:
        print("captures: off (CAPTURE_INTERVAL_MINUTES=0)", flush=True)
    else:
        # AUTH: captures in the user's own logged-in Chrome
        cdp_url = os.environ.get("CAPTURE_CDP_URL") or None
        threading.Thread(target=capture_loop, args=(urls, cdp_url, every), name="captures", daemon=True).start()
        print(f"captures: {len(urls)} page(s) every {every:g} min" + (f" in {cdp_url}" if cdp_url else ""), flush=True)


class Server(ThreadingHTTPServer):
    # http.server turns address reuse on, and on Windows that lets a second server take the same port without an error:
    # both then collect, and the browser may be answered by the old one. Elsewhere it only skips the wait after a restart.
    allow_reuse_address = os.name != "nt"
    # connections waiting to be accepted. The default 5 is less than two open tabs ask for at once (6 each): Windows
    # refused the rest, and a page lost its border, its status or a list
    request_queue_size = 128

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a page closed mid-answer is no error to print
            super().handle_error(request, client_address)


class V6Server(Server):
    address_family = socket.AF_INET6


def main():
    global COLLECTOR
    sys.stdout.reconfigure(errors="replace")  # feed text in log lines must not crash a Windows console
    sys.stderr.reconfigure(errors="replace")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args and not (args[0].isdecimal() and 0 < int(args[0]) < 65536):
        sys.exit(f"not a port number: {args[0]}. Usage: python server.py [port] [--no-collect]")
    port = int(args[0]) if args else 8000
    try:  # before any work on the store: a second server must not get that far
        httpd = Server(("127.0.0.1", port), Handler)
    except OSError as e:
        sys.exit(f"cannot use port {port}: {e}. Is the map already running? Stop it, or pick another port: python server.py 8001")
    con = store.connect()
    try:  # the stored reports, placed again with today's rules: a gazetteer or filter fix reaches them too
        moved, dropped = store.replace_all(con)
    finally:
        con.close()
    print(f"reports re-placed: {moved} moved, {dropped} dropped", flush=True)
    if "--no-collect" not in sys.argv:
        COLLECTOR = Collector()
        COLLECTOR.start()
        start_captures()
        threading.Thread(target=check_traffic, name="traffic check", daemon=True).start()
    # Browsers try "localhost" as ::1 first; with nothing there, Windows waits ~0.2 s per request before falling back to
    # 127.0.0.1. Listening on both loopbacks (and nothing else) answers either at once.
    try:
        v6 = V6Server(("::1", port), Handler)
        threading.Thread(target=v6.serve_forever, name="http ::1", daemon=True).start()
    except OSError:  # IPv6 off on this machine: 127.0.0.1 alone still works
        pass
    print(f"http://localhost:{port}" + ("" if COLLECTOR else "  (not collecting: --no-collect)"), flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
