"""Serve the map page and the JSON API.  python server.py [port]  ->  http://localhost:8000

GET /api/meta[?start=&end=]                    categories with counts (in the range, if given), first/last event time
GET /api/heatmap?start=&end=&categories=&bbox=w,s,e,n&zoom=   [[lat, lng, count], ...]
GET /api/events  (same params)                 raw points, newest first, max 1000
"""
import json
import os
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import store

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=STATIC, **k)

    def do_GET(self):
        u = urlparse(self.path)
        route = {"/api/meta": None, "/api/heatmap": store.heatmap, "/api/events": store.events}
        if u.path not in route:
            return super().do_GET()
        qs = parse_qs(u.query)
        try:
            con = store.connect()
            try:
                fn = route[u.path]
                body = store.meta(con, store.parse_filters(qs) if qs else None) if fn is None else fn(con, store.parse_filters(qs))
            finally:
                con.close()
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:  # e.g. a locked or corrupt db: answer with JSON instead of dropping the connection
            self.log_error("%s: %s", type(e).__name__, e)
            return self._json({"error": f"server error: {type(e).__name__}"}, 500)
        self._json(body)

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


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"http://localhost:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
