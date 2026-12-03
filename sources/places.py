"""Place a post or headline on the map: its own coordinates first, else a Philippine place it names (GeoNames)."""
import csv
import io
import os
import re
import threading
import zipfile

from .common import get

GEONAMES_URL = "https://download.geonames.org/export/dump/PH.zip"  # every place in the Philippines, ~2.5 MB
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEONAMES_FILE = os.path.join(ROOT, "places-ph.txt")  # the populated places of 1,000 people or more, kept from PH.zip
MIN_POPULATION = 1000

# Place names that are also everyday title-case words, generic town-centre names, people in the news, or country names
# Filipino outlets write about ("Jordan" is a destination for overseas workers far more often than the town in Guimaras).
# shortcut: found by auditing the stored Philippine headlines; audit again when new feeds are added
PLACE_STOP = {"police", "union", "liberty", "victory", "progress", "paradise", "mission", "university", "central", "poblacion",
              "proper", "centro", "national", "asia", "time", "airport", "bank", "delta", "george", "david", "wilson",
              "martin", "rama", "date", "santa", "rodriguez", "lopez", "teresa", "solana", "commonwealth", "bel air",
              "mexico", "jordan", "el salvador", "armenia", "gabon",
              # foreign places (and surnames) that Philippine towns are named after; "Toledo City" still matches
              "los angeles", "alaska", "madrid", "barcelona", "boston", "toledo", "valencia", "santiago", "salamanca",
              "granada", "salvador", "victoria", "medina", "cordova", "real",
              # Filipino politicians whose surnames are also towns ("Sara" is the Vice President far more than the Iloilo town)
              "sara", "aquino", "lacson", "roxas", "binay", "bato", "osmena", "osmeña", "laurel", "magsaysay", "ramos", "bautista",
              # people, a Filipino word ("baka", maybe) and a language seen placing headlines; "Luzon" means the island,
              # not the Mindanao village GeoNames lists under that name
              "lourdes", "mina", "loyola", "baka", "cebuano", "luzon"}

# A name inside a longer one is not that place: "San Jose del Monte" is not San Jose. The Philippines shares its Spanish
# names with California and Latin America, so "San Fernando Valley", "Santa Cruz Islands" and the like are skipped too.
BEFORE = {"New", "West", "East", "North", "South", "Los", "Las", "El", "La", "Real"}
AFTER = {"Beach", "County", "Valley", "Mountains", "Islands", "Island", "del", "de"}


COORDS = re.compile(r"(?:[?&](?:q|ll|query)=|/@|#map=\d+/|geo:)(-?\d{1,2}\.\d+)(?:,|%2C|/)\s*(-?\d{1,3}\.\d+)")


_gazetteer = None
_gazetteer_lock = threading.Lock()  # the server's live and history threads may both ask for it first


def gazetteer():
    """lowercase place name -> (population, lat, lng, name); the largest place wins a shared name."""
    global _gazetteer
    with _gazetteer_lock:
        if _gazetteer is None:
            _gazetteer = _load_gazetteer()
    return _gazetteer


def _load_gazetteer():
    if not os.path.exists(GEONAMES_FILE):  # downloaded once; the populated places are kept, written whole, then renamed in
        with zipfile.ZipFile(io.BytesIO(get(GEONAMES_URL))) as z, open(GEONAMES_FILE + ".part", "w", encoding="utf-8") as f:
            for line in io.TextIOWrapper(z.open("PH.txt"), encoding="utf-8"):
                r = line.split("\t")
                if r[6] == "P" and int(r[14] or 0) >= MIN_POPULATION:
                    f.write(line)
        os.replace(GEONAMES_FILE + ".part", GEONAMES_FILE)
    gaz = {}
    with open(GEONAMES_FILE, encoding="utf-8") as f:
        for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            place = (int(r[14] or 0), float(r[4]), float(r[5]), r[1])
            for name in {r[1].lower(), r[2].lower()}:
                # GeoNames lists the big cities as "Cebu City", "Marawi City"; headlines mostly drop the "City". A stopped
                # name stays reachable as "<name> City" ("Toledo City", "Valencia City").
                base = name.removesuffix(" city")
                for key in {name, base} if base not in PLACE_STOP else {base + " city"}:
                    if len(key) >= 4 and key not in PLACE_STOP and place > gaz.get(key, (-1,)):
                        gaz[key] = place
    return gaz


def locate(text, raw=""):
    """(lat, lng, located, place): the post's own coordinates (raw may hold links or HTML) -> 'point',
    else the biggest Philippine place it names -> 'name'. None when it gives neither."""
    for lat, lng in COORDS.findall(raw + " " + text):
        if abs(float(lat)) <= 90 and abs(float(lng)) <= 180:
            return float(lat), float(lng), "point", None
    # shortcut: capitalized Latin-script names only, biggest place wins; lowercase names are missed
    words = re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", text)
    gaz, best = gazetteer(), None
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            seq = words[i:i + n]
            if (i and words[i - 1] in BEFORE) or words[i + n:i + n + 1] and words[i + n] in AFTER:
                continue
            place = all(w[0].isupper() for w in seq) and gaz.get(" ".join(seq).lower())
            if place and (best is None or place > best):
                best = place
    return (best[1], best[2], "name", best[3]) if best else None
