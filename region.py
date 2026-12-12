"""The area this map keeps: the Philippines' land, plus the sea inside the Philippine Area of Responsibility (PAR),
where PAGASA tracks typhoons and offshore earthquakes are felt. Reports on other countries' land are dropped, even
inside PAR (southern Taiwan, northern Sabah)."""
import json
import os

REGION = "PH"
# PAGASA's PAR, (lng, lat) corners: 5N 115E, 15N 115E, 21N 120E, 25N 120E, 25N 135E, 5N 135E
PAR = [(115, 5), (115, 15), (120, 21), (120, 25), (135, 25), (135, 5)]
# Tawi-Tawi's southern islands (Sitangkai, Sibutu, Simunul) lie south of PAR's 5N edge and are too small for the 1:50m
# borders: without this box every report there was dropped. Sabah's coast is west of 119E, so no foreign land falls in it.
SOUTH_SULU = [(119.2, 4.4), (119.2, 5), (120.3, 5), (120.3, 4.4)]
COUNTRIES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "countries.geojson")
LAT_BOX, LNG_BOX = (4, 25.5), (114.5, 135.5)  # PAR and the Philippines' land: nothing outside it is kept


def _inside(lng, lat, ring):
    """Ray casting: is (lng, lat) inside the polygon ring [(lng, lat), ...]?"""
    hit, j = False, len(ring) - 1
    for i in range(len(ring)):
        (xi, yi), (xj, yj) = ring[i], ring[j]
        if (yi > lat) != (yj > lat) and lng < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            hit = not hit
        j = i
    return hit


_land = None  # [(iso, (w, s, e, n), outer ring, holes)] for every country polygon that reaches the box


def _load():
    global _land
    if _land is None:
        with open(COUNTRIES_FILE, encoding="utf-8") as f:
            features = json.load(f)["features"]
        land = []  # built whole, then published: the pull threads start together, and one reading a half-built list
        for ft in features:  # took Taiwan's or Sabah's land for open sea inside PAR
            geo = ft["geometry"]
            for poly in [geo["coordinates"]] if geo["type"] == "Polygon" else geo["coordinates"]:
                xs, ys = [p[0] for p in poly[0]], [p[1] for p in poly[0]]
                box = (min(xs), min(ys), max(xs), max(ys))
                if box[2] >= LNG_BOX[0] and box[0] <= LNG_BOX[1] and box[3] >= LAT_BOX[0] and box[1] <= LAT_BOX[1]:
                    land.append((ft["properties"]["iso"], box, poly[0], poly[1:]))
        _land = land
    return _land


def country_at(lat, lng):
    """ISO code of the country whose land holds the point (only countries near the region), or None at sea."""
    for iso, (w, s, e, n), outer, holes in _load():
        if w <= lng <= e and s <= lat <= n and _inside(lng, lat, outer) and not any(_inside(lng, lat, h) for h in holes):
            return iso
    return None


def keep(lat, lng):
    """True when a report at (lat, lng) belongs to the region: on Philippine land, or at sea inside PAR."""
    if not (LAT_BOX[0] <= lat <= LAT_BOX[1] and LNG_BOX[0] <= lng <= LNG_BOX[1]):
        return False  # most of the world stops here, before any polygon test
    land = country_at(lat, lng)
    if land is not None:
        return land == REGION
    if not (_inside(lng, lat, PAR) or _inside(lng, lat, SOUTH_SULU)):
        return False
    # at sea on the 1:50m borders; a neighbour's coastal town (Sandakan, Kota Kinabalu) lands here too, so a sea point
    # with foreign land within 0.1 degree (about 11 km) belongs to that country
    near = {country_at(lat + dy, lng + dx) for dy in (-.1, 0, .1) for dx in (-.1, 0, .1)} - {None}
    return near <= {REGION}
