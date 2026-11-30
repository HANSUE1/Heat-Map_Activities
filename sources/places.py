"""Place a post or headline on the map: its own coordinates first, else a city it names (GeoNames)."""
import csv
import io
import json
import os
import re
import threading
import zipfile

from .common import get

GEONAMES_URL = "https://download.geonames.org/export/dump/cities15000.zip"


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEONAMES_FILE = os.path.join(ROOT, "cities15000.txt")
COUNTRIES_FILE = os.path.join(ROOT, "static", "countries.geojson")


# City names that are also everyday or title-case words ("Police" is a town in Poland, "Man" one in Ivory Coast),
# or the names of people in the news ("Vladimir" is Putin far more often than the city)
# shortcut: names found by auditing one week of headlines; audit again when new feeds are added
PLACE_STOP = {"police", "mobile", "reading", "nice", "split", "bath", "most", "mission", "hope", "union", "independence",
              "enterprise", "normal", "paradise", "liberty", "orange", "university", "central", "republic", "best",
              "deal", "march", "marina", "sale", "breaking", "update", "video", "live", "news", "flood", "riot",
              "asia", "europe", "africa", "america", "time", "airport", "hurricane", "opportunity", "federal", "delta",
              "young", "than", "bank", "sabha", "leer", "george", "david", "wilson", "martin", "vladimir", "rama", "tata", "asha",
              "liberal", "mercedes", "date"}

# A region a headline names counts as a city only when the city lies in that region's country:
# "Albania" is also a town in Colombia, "Lebanon" one in Tennessee, "Florida" one in Cuba, "Ontario" one in California.
STATES = {"US": """alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii idaho illinois
indiana iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri montana nebraska
nevada ohio oklahoma oregon pennsylvania tennessee texas utah vermont virginia washington wisconsin wyoming""",
          "CA": "alberta manitoba ontario quebec québec saskatchewan yukon nunavut", "AU": "queensland victoria tasmania"}

# A name inside a longer one is not that place: "New Mexico" is not Mexico, "West Bank" not Bank, "Hermosa Beach" not Hermosa
BEFORE, AFTER = {"New", "West", "East", "North", "South"}, {"Beach", "County"}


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
    regions = {}  # lowercase region name -> the country codes a same-named city may have
    with open(COUNTRIES_FILE, encoding="utf-8") as f:
        for ft in json.load(f)["features"]:
            regions.setdefault(ft["properties"]["name"].lower(), set()).add(ft["properties"]["iso"])
    for cc, names in STATES.items():
        for n in names.split():
            regions.setdefault(n, set()).add(cc)
    gaz = {}
    with open(GEONAMES_FILE, encoding="utf-8") as f:
        for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            city = (int(r[14] or 0), float(r[4]), float(r[5]), r[1])
            for name in {r[1].lower(), r[2].lower()}:
                if (len(name) >= 4 and name not in PLACE_STOP and r[8] in regions.get(name, {r[8]})
                        and city > gaz.get(name, (-1,))):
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
            if (i and words[i - 1] in BEFORE) or words[i + n:i + n + 1] and words[i + n] in AFTER:
                continue
            city = all(w[0].isupper() for w in seq) and gaz.get(" ".join(seq).lower())
            if city and (best is None or city > best):
                best = city
    return (best[1], best[2], "name", best[3]) if best else None
