"""Place a post or headline on the map: its own coordinates first, else a Philippine town it names, else a province it
names (GeoNames)."""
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
AREAS_FILE = os.path.join(ROOT, "places-ph-provinces.txt")  # the provinces (GeoNames ADM2), kept from the same zip
MIN_POPULATION = 1000
# What headlines call a city that GeoNames names otherwise
ALIASES = {"gensan": "general santos", "cdo": "cagayan de oro", "qc": "quezon city", "negocc": "negros occidental",
           "negor": "negros oriental", "sugbo": "cebu", "legazpi": "legaspi", "tagum": "magugpo poblacion",
           "parañaque": "paranaque"}
# Lowercase words a place name may hold between capitalized ones: "Agusan del Sur", "Cagayan de Oro"
JOINERS = {"de", "del", "la"}
# shortcut: a city that shares a province's name keeps it from this size up (Cebu City, Iloilo); Isabela City (130,000)
# yields to Isabela province. Tune it if a province's news lands on its namesake city.
BIG_CITY = 150_000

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
              "lourdes", "mina", "loyola", "baka", "cebuano", "luzon",
              # names that placed headlines in Dec 2026 but meant people or things: Sen. Joel Villanueva, ex-Chief Justice
              # Panganiban, people named Allen and Alfonso, Stephen Curry, Ninoy Aquino airport, Upsilon Sigma Phi
              "villanueva", "panganiban", "allen", "alfonso", "curry", "ninoy", "sigma",
              # the re-scan of 11 Dec 2026: bare "Quezon" is the province ("Quezon City" still matches), "Pag-asa" is hope
              # (a 4Ps slogan; "Pag-asa Island" is skipped anyway), Andres Bonifacio the hero, abaca the fibre, Caraga the region
              "quezon", "pag-asa", "andres bonifacio", "abaca", "caraga",
              # the national hero, not the Palawan town; read whole since "del" and "de" names match (Dec 2026)
              "jose rizal"}

# A name inside a longer one is not that place: "San Jose del Monte" is not San Jose. The Philippines shares its Spanish
# names with California and Latin America, so "San Fernando Valley", "Santa Cruz Islands" and the like are skipped too.
# A province or hero's name inside a longer one is not the province either: "Jose Rizal", "Rizal Park", "Sulu Sea".
BEFORE = {"New", "West", "East", "North", "South", "Los", "Las", "El", "La", "Real", "Jose", "José", "Dr", "del"}  # "Gregorio del Pilar"
AFTER = {"Beach", "County", "Valley", "Mountains", "Islands", "Island", "del", "de", "Park", "Avenue", "Street", "Day",
         "Monument", "Sea", "Strait", "time", "Time"}  # "(Manila time)" ends every PHIVOLCS-style quake headline


# Manila's districts (GeoNames' ADM3 points): most are listed with no population, so the 1,000 floor drops them and "a bar
# in Intramuros, Manila" landed on the city's centre. A district beats Manila, never another town ("Santa Ana, Cagayan").
DISTRICTS = {"intramuros": (14.5904, 120.97533), "binondo": (14.60108, 120.97541), "ermita": (14.58384, 120.98229),
             "malate": (14.56834, 120.9907), "tondo": (14.61667, 120.96667), "quiapo": (14.59852, 120.98595),
             "pandacan": (14.58988, 121.00641), "port area": (14.58884, 120.96508), "sampaloc": (14.60532, 121.00363),
             "santa cruz": (14.61174, 120.98265), "paco": (14.58464, 120.99561), "san nicolas": (14.59905, 120.96802),
             "santa ana": (14.581, 121.014), "santa mesa": (14.601, 121.0151)}

COORDS = re.compile(r"(?:[?&](?:q|ll|query)=|/@|#map=\d+/|geo:)(-?\d{1,2}\.\d+)(?:,|%2C|/)\s*(-?\d{1,3}\.\d+)")


_gazetteer = _areas = None
_local = {}  # (lowercase town name, province code) -> the biggest town of that name in that province
_gazetteer_lock = threading.Lock()  # the server's live and history threads may both ask for it first


def gazetteer():
    """lowercase place name -> (population, lat, lng, name); the largest place wins a shared name."""
    global _gazetteer
    with _gazetteer_lock:
        if _gazetteer is None:
            _gazetteer = _load_gazetteer(_local)
    return _gazetteer


def areas():
    """lowercase province name -> (population, lat, lng, name, province code), as gazetteer() for towns."""
    global _areas
    with _gazetteer_lock:
        if _areas is None:
            _areas = _load_areas()
    return _areas


def _is_town(r):
    return r[6] == "P" and int(r[14] or 0) >= MIN_POPULATION


def _is_province(r):  # GeoNames also files Metro Manila's districts and Cotabato City as ADM2: not provinces
    return r[7] == "ADM2" and int(r[14] or 0) > 0 and not r[1].endswith(" City")


def _download():
    """PH.zip, downloaded once: the towns and the provinces are kept, each written whole, then renamed in."""
    with zipfile.ZipFile(io.BytesIO(get(GEONAMES_URL))) as z:
        lines = list(io.TextIOWrapper(z.open("PH.txt"), encoding="utf-8"))
    for path, keep in ((GEONAMES_FILE, _is_town), (AREAS_FILE, _is_province)):
        with open(path + ".part", "w", encoding="utf-8") as f:
            f.writelines(line for line in lines if keep(line.split("\t")))
        os.replace(path + ".part", path)


def _rows(path):
    if not os.path.exists(path):
        _download()
    with open(path, encoding="utf-8") as f:
        yield from csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)


def _load_areas():
    out = {}
    for r in _rows(AREAS_FILE):
        place = (int(r[14] or 0), float(r[4]), float(r[5]), r[1].removeprefix("Province of "), f"{r[10]}.{r[11]}")
        for name in {r[1], r[2]}:
            key = name.removeprefix("Province of ").lower()
            if len(key) >= 4 and place > out.get(key, (-1,)):
                out[key] = place
    return out


def _load_gazetteer(local=None):
    """The towns by name; also fills local, when given, by (name, province code)."""
    gaz = {}
    for r in _rows(GEONAMES_FILE):
        place, code = (int(r[14] or 0), float(r[4]), float(r[5]), r[1]), f"{r[10]}.{r[11]}"
        for name in {r[1].lower(), r[2].lower()}:
            # GeoNames lists the big cities as "Cebu City", "Marawi City"; headlines mostly drop the "City". A stopped
            # name stays reachable as "<name> City" ("Toledo City", "Valencia City").
            base = name.removesuffix(" city")
            for key in {name, base} if base not in PLACE_STOP else {base + " city"}:
                if len(key) >= 4 and key not in PLACE_STOP:
                    if place > gaz.get(key, (-1,)):
                        gaz[key] = place
                    if local is not None and place > local.get((key, code), (-1,)):
                        local[key, code] = place
    return gaz


def within(town, province):
    """Whether a town locate() named is one listed in a province locate() named."""
    code = areas().get(province.lower(), ())[4:]
    return bool(code) and (town.lower(), code[0]) in _local


def locate(text, raw="", province=None):
    """(lat, lng, located, place): the post's own coordinates (raw may hold links or HTML) -> 'point',
    else a town in the province given, when one is named (a headline's own province beats its bureau's city),
    else the biggest Philippine town it names -> 'name', else the biggest province -> 'area'. None when it gives none.
    A town always beats a province ("Angeles, Pampanga" is Angeles). A name both share is the city when it is a big one
    ("Cebu" is Cebu City), else the province ("Leyte" is the province, not the town of 40,000). A name's words are
    used once, longest name first ("Davao Oriental" is not also Davao). A town followed by a province is the one in
    that province ("Pilar, Bohol" is not the bigger Pilar in Bataan), or that province when the list has no such town."""
    for lat, lng in COORDS.findall(raw + " " + text):
        if abs(float(lat)) <= 90 and abs(float(lng)) <= 180:
            return float(lat), float(lng), "point", None
    # shortcut: capitalized Latin-script names only, biggest place wins; lowercase names are missed
    words = re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", text)
    gaz, provinces, district = gazetteer(), areas(), None
    used, found = set(), {}  # found: first word -> (word after the name, key, town, province)
    for n in (4, 3, 2, 1):
        for i in range(len(words) - n + 1):
            seq = words[i:i + n]
            if used.intersection(range(i, i + n)) or not (seq[0][0].isupper() and seq[-1][0].isupper()) or not all(
                    w[0].isupper() or w in JOINERS for w in seq) or (i and words[i - 1] in BEFORE and i - 1 not in used) or (
                    words[i + n:i + n + 1] and words[i + n] in AFTER):
                continue
            key = " ".join(seq).lower()
            key = ALIASES.get(key, key)
            t, a = gaz.get(key), provinces.get(key)
            if not (t or a or key in DISTRICTS):
                continue
            used.update(range(i, i + n))
            found[i] = (i + n, key, t, a)
            if key in DISTRICTS:
                district = district or (*DISTRICTS[key], " ".join(seq).title() + ", Manila")
    town = area = None  # town: (in the province given, place)
    qualifiers, home = set(), provinces.get((province or "").lower(), ())[4:]
    for i, (end, key, t, a) in sorted(found.items()):
        if i in qualifiers:
            continue
        q = found.get(end, (0, "", None, None))[3]
        if t and q and q[4:] and key not in provinces:  # "Pilar, Bohol": the Pilar in Bohol, else Bohol itself
            qualifiers.add(end)
            t = _local.get((key, q[4]))
            area = area if t else max(area or q, q)
        if a and (not t or t[0] < BIG_CITY):
            area = max(area or a, a)
        elif t:
            near = home and _local.get((key, home[0]))
            town = max(town or (False, t), (bool(near), near or t))
    town = town and town[1]
    if district and (not town or town[3] == "Manila"):
        return district[0], district[1], "name", district[2]
    if town:
        return town[1], town[2], "name", town[3]
    return (area[1], area[2], "area", area[3]) if area else None
