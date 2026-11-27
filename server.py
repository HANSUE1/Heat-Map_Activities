"""Serve the map page and the JSON API.  python server.py [port]  ->  http://localhost:8000

GET /api/meta                                  categories with counts, first/last event time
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
        try:
            con = store.connect()
            try:
                fn = route[u.path]
                body = store.meta(con) if fn is None else fn(con, store.parse_filters(parse_qs(u.query)))
            finally:
                con.close()
        except ValueError as e:
            return self._json({"error": str(e)}, 400)
        self._json(body)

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
