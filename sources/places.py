"""Place a post or headline on the map: its own coordinates first, else a city it names (GeoNames)."""
import csv
import io
import os
import re
import threading
import zipfile

from .common import get

GEONAMES_URL = "https://download.geonames.org/export/dump/cities15000.zip"


GEONAMES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cities15000.txt")


# City names that are also everyday or title-case words ("Police" is a town in Poland, "Man" one in Ivory Coast)
PLACE_STOP = {"police", "mobile", "reading", "nice", "split", "bath", "most", "mission", "hope", "union", "independence",
              "enterprise", "normal", "paradise", "liberty", "orange", "university", "central", "republic", "best",
              "deal", "march", "marina", "sale", "breaking", "update", "video", "live", "news", "flood", "riot"}


COORDS = re.compile(r"(?:[?&](?:q|ll|query)=|/@|#map=\d+/|geo:)(-?\d{1,2}\.\d+)(?:,|%2C|/)\s*(-?\d{1,3}\.\d+)")


_gazetteer = None
_gazetteer_lock = threading.Lock()  # the server's live and history threads may both ask for it first


def gazetteer():
    """lowercase city name -> (population, lat, lng, name); the largest city wins a shared name."""
    global _gazetteer
    with _gazetteer_lock:
        if _gazetteer is None:
            _gazetteer = _load_gazetteer()
    return _gazetteer


def _load_gazetteer():
    if not os.path.exists(GEONAMES_FILE):  # ~3 MB zip, downloaded once; written whole, then renamed into place
        with zipfile.ZipFile(io.BytesIO(get(GEONAMES_URL))) as z, open(GEONAMES_FILE + ".part", "wb") as f:
            f.write(z.read("cities15000.txt"))
        os.replace(GEONAMES_FILE + ".part", GEONAMES_FILE)
    gaz = {}
    with open(GEONAMES_FILE, encoding="utf-8") as f:
        for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            city = (int(r[14] or 0), float(r[4]), float(r[5]), r[1])
            for name in {r[1].lower(), r[2].lower()}:
                if len(name) >= 4 and name not in PLACE_STOP and city > gaz.get(name, (-1,)):
                    gaz[name] = city
    return gaz


def locate(text, raw=""):
    """(lat, lng, located, place): the post's own coordinates (raw may hold links or HTML) -> 'point',
    else the biggest city it names -> 'name'. None when it gives neither."""
    for lat, lng in COORDS.findall(raw + " " + text):
        if abs(float(lat)) <= 90 and abs(float(lng)) <= 180:
            return float(lat), float(lng), "point", None
    # shortcut: capitalized Latin-script names only, biggest city wins; lowercase or non-Latin names are missed
    words = re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", text)
    gaz, best = gazetteer(), None
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            seq = words[i:i + n]
            city = all(w[0].isupper() for w in seq) and gaz.get(" ".join(seq).lower())
            if city and (best is None or city > best):
                best = city
    return (best[1], best[2], "name", best[3]) if best else None
