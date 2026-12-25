"""Live road traffic from TomTom's vector flow tiles (Orbis Maps, free key: TOMTOM_API_KEY in .env).

Not a feed of reports: server.py asks for a tile when the map shows it, and nothing is stored. Each road piece carries
its speed now as a share of its free-flow speed, which sets its level.
https://docs.tomtom.com/traffic-api/documentation/tomtom-orbis-maps/v1/traffic-flow/vector-flow-tiles
"""
import math
import os
import struct
import threading
import time
import urllib.error
from http.client import HTTPException

import region
from sources.common import get

URL = ("https://api.tomtom.com/maps/orbis/traffic/tile/flow/{z}/{x}/{y}.pbf"
       "?apiVersion=1&tags=relative_speed,road_closure&key={key}")
ZOOMS = range(6, 16)  # TomTom's tiles are empty below 6; the map stops at 16, which takes 512 px tiles of 15
EXTENT = 4096         # a tile's own coordinates run 0 to EXTENT on both axes
CACHE_S, CACHE_TILES = 60, 400
TIMEOUT_S = 10        # a browser keeps 6 connections to a server: tiles that hang would hold up the map's own data
NO_KEY = "set TOMTOM_API_KEY in .env (free key from developer.tomtom.com), then restart server.py"

_cache = {}  # (z, x, y) -> (monotonic time it expires, roads)
_lock = threading.Lock()


class Unavailable(Exception):
    """No live traffic, with a reason the map can show."""


def level(speed):
    """Speed now over free-flow speed -> level. The same cuts as TomTom's own "relative0" style."""
    return "heavy" if speed < .35 else "moderate" if speed < .75 else "light"


def _varint(buf, i):
    n = shift = 0
    while True:
        b = buf[i]
        i += 1
        n |= (b & 127) << shift
        if b < 128:
            return n, i
        shift += 7


def _varints(buf):
    i = 0
    while i < len(buf):
        n, i = _varint(buf, i)
        yield n


def _fields(buf):
    """(field number, value) of a protobuf message: bytes for nested fields, numbers for the rest."""
    i = 0
    while i < len(buf):
        tag, i = _varint(buf, i)
        kind = tag & 7
        if kind == 0:
            v, i = _varint(buf, i)
        elif kind == 1:
            v, i = struct.unpack_from("<d", buf, i)[0], i + 8
        elif kind == 2:
            n, i = _varint(buf, i)
            v, i = buf[i:i + n], i + n
            if len(v) < n:
                raise ValueError("tile cut short")
        elif kind == 5:
            v, i = struct.unpack_from("<f", buf, i)[0], i + 4
        else:
            raise ValueError(f"not a vector tile: wire type {kind}")
        yield tag >> 3, v


def _lines(geometry):
    """A feature's geometry -> its lines, each [x0, y0, x1, y1, ...]. Points come as steps from the one before."""
    lines, x, y, ints = [], 0, 0, iter(geometry)
    for head in ints:
        if head & 7 not in (1, 2):  # 7 closes a polygon, which a road never is
            continue
        for _ in range(head >> 3):
            dx, dy = next(ints), next(ints)
            x += dx >> 1 ^ -(dx & 1)
            y += dy >> 1 ^ -(dy & 1)
            if head & 7 == 1:
                lines.append([])
            lines[-1] += x, y
    return [ln for ln in lines if len(ln) >= 4]


def parse_flow(data):
    """A TomTom flow tile (Mapbox Vector Tile) -> {level: [line, ...]}."""
    roads = {"heavy": [], "moderate": [], "light": [], "closed": []}
    for layer in (v for f, v in _fields(data) if f == 3):
        keys, values, features = [], [], []
        for f, v in _fields(layer):
            if f == 2:
                features.append(v)
            elif f == 3:
                keys.append(v.decode())
            elif f == 4:
                values.append(next((x for _, x in _fields(v)), None))
        for feature in features:
            got = dict(_fields(feature))
            tags = list(_varints(got.get(2, b"")))
            props = {keys[k]: values[v] for k, v in zip(tags[::2], tags[1::2])}
            speed = props.get("relative_speed")
            name = "closed" if props.get("road_closure") else level(speed) if speed is not None else None
            if name:
                roads[name] += _lines(_varints(got.get(4, b"")))
    return roads


def _abroad(line, z, x, y):
    """Does this line start in another country, its coast included? (Sabah shares tiles with Tawi-Tawi and Palawan.)"""
    lng = (x + line[0] / EXTENT) / 2 ** z * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + line[1] / EXTENT) / 2 ** z))))
    return not region.keep(lat, lng)


def tile(z, x, y):
    """{level: [line, ...]} for one tile, Philippine roads only, at most CACHE_S old."""
    if z not in ZOOMS or not (0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValueError(f"no traffic tile {z}/{x}/{y}")
    key = os.environ.get("TOMTOM_API_KEY")
    if not key:
        raise Unavailable(NO_KEY)
    now = time.monotonic()
    with _lock:
        hit = _cache.get((z, x, y))
    if hit and hit[0] > now:
        return hit[1]
    try:
        data = get(URL.format(z=z, x=x, y=y, key=key), tries=1, timeout=TIMEOUT_S)
    except urllib.error.HTTPError as e:
        why = {401: "TomTom refused the key: check TOMTOM_API_KEY in .env",
               403: "TomTom refused the key: check TOMTOM_API_KEY in .env, and that Traffic is on for it",
               429: "TomTom's request limit is reached"}.get(e.code, "TomTom did not answer")
        raise Unavailable(f"{why} (HTTP {e.code})") from None
    except (OSError, HTTPException) as e:  # HTTPException: a reply cut short
        raise Unavailable(f"TomTom could not be reached ({type(e).__name__})") from None
    roads = {name: [ln for ln in lines if not _abroad(ln, z, x, y)] for name, lines in parse_flow(data).items()}
    with _lock:
        if len(_cache) >= CACHE_TILES:
            _cache.clear()
        _cache[(z, x, y)] = (now + CACHE_S, roads)
    return roads
