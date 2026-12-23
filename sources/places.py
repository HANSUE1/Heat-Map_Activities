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
           "negor": "negros oriental", "sugbo": "cebu", "legazpi": "legaspi", "parañaque": "paranaque", "maynila": "manila",
           "kalakhang maynila": "metro manila", "ncr": "metro manila", "kalookan": "caloocan",
           "iligan city": "iligan",  # GeoNames lists both, 17 km apart; "Iligan" is the one on the city
           "panatag shoal": "scarborough shoal", "bajo de masinloc": "scarborough shoal",
           "second thomas shoal": "ayungin shoal", "camsur": "camarines sur", "camnorte": "camarines norte",
           "cam sur": "camarines sur", "cam norte": "camarines norte", "negros occ": "negros occidental", "negros or": "negros oriental",
           "occ mindoro": "occidental mindoro", "or mindoro": "oriental mindoro", "mt province": "mountain province",
           "bulkang kanlaon": "kanlaon", "bulkang mayon": "mayon", "bulkang taal": "taal volcano", "canlaon volcano": "kanlaon",
           "bonifacio global city": "bgc", "cebu it park": "it park"} | {
    f"{p} {side}": f"{p} del {side}" for p in ("agusan", "davao", "lanao", "surigao", "zamboanga") for side in ("norte", "sur")}
# Towns GeoNames lists under the name of their centre
RENAMED = {"Magugpo Poblacion": "Tagum City"}
# Places headlines name that GeoNames files as neither a town nor a province: (rank, lat, lng, name). A province beats
# the capital region, a shoal beats the province it lies off.
REGIONS = {"metro manila": (0, 14.58, 121.03, "Metro Manila"),
           "scarborough shoal": (10**8, 15.15, 117.75, "Scarborough Shoal"),
           # split into two provinces in 2022, but headlines still use the one name
           "maguindanao": (1, 7.05, 124.4, "Maguindanao"),
           "kanlaon": (10**8, 10.412, 123.132, "Kanlaon Volcano"), "mayon": (10**8, 13.257, 123.685, "Mayon Volcano"),
           "taal volcano": (10**8, 14.002, 120.993, "Taal Volcano"), "bulusan volcano": (10**8, 12.77, 124.05, "Bulusan Volcano"),
           "pinatubo": (10**8, 15.13, 120.35, "Mount Pinatubo"),
           # city districts headlines name alone
           "cubao": (10**8, 14.6188, 121.0537, "Cubao, Quezon City"), "bgc": (10**8, 14.5507, 121.047, "BGC, Taguig"),
           "alabang": (10**8, 14.418, 121.04, "Alabang, Muntinlupa"), "it park": (10**8, 10.3301, 123.907, "IT Park, Cebu City"),
           "mactan": (10**8, 10.3, 123.97, "Mactan, Cebu"), "naia": (10**8, 14.5086, 121.0194, "NAIA, Pasay"),
           "ayungin shoal": (10**8, 9.73, 115.87, "Ayungin Shoal")}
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
              # a headline word in a link: "post bail for murder"
              "bail",
              # the national hero, not the Palawan town; read whole since "del" and "de" names match (Dec 2026)
              "jose rizal",
              # the audit of 17 Dec 2026. Filipino and English words ("Simbang Gabi", "Bahay ni Kuya", "24 Oras", "Gang leader")
              "gabi", "bahay", "gang", "oras", "parang", "polo", "batas", "solo", "masaya", "bantay", "unidos", "nato", "naval",
              "pang", "lupon", "maya", "mabuhay", "malaya", "satan", "pura", "orion", "labrador", "bago", "katipunan", "españa",
              "espana", "mamala", "tinutulan", "mayo", "aplaya", "lanao", "agusan", "batasan", "magallanes",
              # people
              "napoles", "mariano", "perez", "diaz", "leon", "luna", "javier", "burgos", "herrera", "tamayo", "sison", "tolosa",
              "estrella", "castillo", "espiritu", "del rosario", "carmelo", "carmen", "alicia", "avila", "aguilar", "jimenez",
              "jones", "miranda", "morales", "rosales", "ramon", "imelda", "vargas", "wright", "villamor", "uson", "ivana",
              "hernani", "enrile", "flora", "gloria", "loreto", "concepcion", "balagtas", "baco", "yook", "trinidad", "cartagena",
              "davila", "talavera", "isabel", "ocampo", "pastrana", "mexico city",
              # saints: cities abroad, schools, a company, an image of Our Lady
              "guadalupe", "rosario", "san antonio", "san diego", "san francisco", "san jose", "san mateo", "san miguel",
              "san pedro", "san sebastian", "san agustin", "santa clara", "santa cruz", "santa rosa", "santo tomas"}
# A stopped name still counts when its own province follows: "Luna, Apayao", "Santa Cruz, Province of Zambales"
TO_PROVINCE = {"town", "in", "sa", "ng", "Province", "province", "of"}

# A name inside a longer one is not that place: "San Jose del Monte" is not San Jose. The Philippines shares its Spanish
# names with California and Latin America, so "San Fernando Valley", "Santa Cruz Islands" and the like are skipped too.
# A province or hero's name inside a longer one is not the province either: "Jose Rizal", "Rizal Park", "Sulu Sea".
BEFORE = {"New", "West", "East", "North", "South", "Los", "Las", "El", "La", "Real", "Jose", "José", "Dr", "del",  # "Gregorio del Pilar"
          "De", "Del"}  # "Kim De Leon"
AFTER = {"Beach", "County", "Valley", "Mountains", "Islands", "Island", "del", "de", "Park", "Avenue", "Street", "Day",
         "Monument", "Sea", "Strait", "Reef", "Memorial", "Grandstand", "Boulevard", "Film", "Pacific", "Electric",
         "Bulletin", "Times", "News",  # a newspaper: "told The Manila Times"
         "time", "Time"}  # "(Manila time)" ends every PHIVOLCS-style quake headline


# Manila's districts (GeoNames' ADM3 points): most are listed with no population, so the 1,000 floor drops them and "a bar
# in Intramuros, Manila" landed on the city's centre. A district beats Manila, never another town ("Santa Ana, Cagayan").
DISTRICTS = {"intramuros": (14.5904, 120.97533), "binondo": (14.60108, 120.97541), "ermita": (14.58384, 120.98229),
             "malate": (14.56834, 120.9907), "tondo": (14.61667, 120.96667), "quiapo": (14.59852, 120.98595),
             "pandacan": (14.58988, 121.00641), "port area": (14.58884, 120.96508), "sampaloc": (14.60532, 121.00363),
             "santa cruz": (14.61174, 120.98265), "paco": (14.58464, 120.99561), "san nicolas": (14.59905, 120.96802),
             "santa ana": (14.581, 121.014), "santa mesa": (14.601, 121.0151)}

# "Batangas Rep. Gerville Luistro", "Leyte 3rd district Rep.": the seat a lawmaker holds, not where the news is
SEAT = re.compile(r"(?: City)?(?: (?:st|nd|rd|th|[Ll]one))?(?: [Dd]istrict)? (?:Reps?|Representatives?|Congress(?:wo)?man|[Ss]olons?)\b")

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
            _areas = _load_areas() | REGIONS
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
        place, code = (int(r[14] or 0), float(r[4]), float(r[5]), RENAMED.get(r[1], r[1])), f"{r[10]}.{r[11]}"
        for name in {place[3].lower(), r[2].lower()}:
            # GeoNames lists the big cities as "Cebu City", "Marawi City"; headlines mostly drop the "City". A stopped
            # name stays reachable as "<name> City" ("Toledo City", "Valencia City").
            base = name.removesuffix(" city")
            for key in {name, base} if base not in PLACE_STOP else {base + " city"}:
                if len(key) >= 4 and key not in PLACE_STOP and place > gaz.get(key, (-1,)):
                    gaz[key] = place
            for key in {name, base}:  # a stopped name too: locate() takes it beside its province
                if local is not None and place > local.get((key, code), (-1,)):
                    local[key, code] = place
    return gaz


def within(town, province):
    """Whether a town locate() named is one listed in a province locate() named."""
    code = areas().get(province.lower(), ())[4:]
    return bool(code) and (town.lower(), code[0]) in _local


def _beside(key, after):
    """The town of a stopped name, when the words after it name a province that has one, else None."""
    after = [w for w in after if w not in TO_PROVINCE]
    for n in (3, 2, 1):
        name = " ".join(after[:n]).lower()
        q = _areas.get(ALIASES.get(name, name)) if len(after) >= n else None
        if q:
            return _local.get((key, q[4])) if q[4:] else None


# a game abroad told in local time: "Miyerkules ng gabi (Huwebes sa Maynila)" put the Lakers on Manila
LOCAL_TIME = re.compile(r"\([^()]*\b(?:Lunes|Martes|Miyerkules|Huwebes|Biyernes|Sabado|Linggo|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day)\b"
                        r"[^()]*\b(?:Maynila|Manila|Manila time)\)", re.I)


def locate(text, raw="", province=None):
    """(lat, lng, located, place): the post's own coordinates (raw may hold links or HTML) -> 'point',
    else a town in the province given, when one is named (a headline's own province beats its bureau's city),
    else the biggest Philippine town it names -> 'name', else the biggest province -> 'area'. None when it gives none.
    A town always beats a province ("Angeles, Pampanga" is Angeles). A name both share is the city when it is a big one
    ("Cebu" is Cebu City), else the province ("Leyte" is the province, not the town of 40,000). A name's words are
    used once, longest name first ("Davao Oriental" is not also Davao). A town followed by a province is the one in
    that province ("Pilar, Bohol" is not the bigger Pilar in Bataan), or that province when the list has no such town.
    A name several provinces share is the town in one the text names ("Palawan police ... in Taytay")."""
    for lat, lng in COORDS.findall(raw + " " + text):
        if abs(float(lat)) <= 90 and abs(float(lng)) <= 180:
            return float(lat), float(lng), "point", None
    text = LOCAL_TIME.sub(" ", text)
    # shortcut: capitalized Latin-script names only, biggest place wins; lowercase names are missed
    words = re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", text)
    gaz, provinces, district = gazetteer(), areas(), None
    home = provinces.get((province or "").lower(), ())[4:]
    used, found = set(), {}  # found: first word -> (word after the name, key, town, province)
    for n in (4, 3, 2, 1):
        for i in range(len(words) - n + 1):
            seq = words[i:i + n]
            if used.intersection(range(i, i + n)) or not (seq[0][0].isupper() and seq[-1][0].isupper()) or not all(
                    w[0].isupper() or w in JOINERS for w in seq) or (i and words[i - 1] in BEFORE and i - 1 not in used) or (
                    words[i + n:i + n + 1] and (words[i + n].title() if words[i + n].isupper() else words[i + n]) in AFTER):
                continue
            key = " ".join(seq).lower()
            key = ALIASES.get(key, key)
            t, a = gaz.get(key), provinces.get(key)
            if key in PLACE_STOP and not a:
                t = t or _beside(key, words[i + n:i + n + 5])
                if not t and home and i and words[i - 1] in ("in", "sa"):  # "crash in Concepcion", in Iloilo's own paper
                    t = _local.get((key, home[0]))
            # "Santa Cruz" alone is as often Laguna's, Zambales's or California's as Manila's
            in_manila = key in DISTRICTS and (key not in PLACE_STOP or "Manila" in words or "Maynila" in words)
            if not (t or a or in_manila):
                continue
            used.update(range(i, i + n))
            if SEAT.match(" " + " ".join(words[i + n:i + n + 5])):
                continue
            found[i] = (i + n, key, t, a)
            if in_manila:
                district = district or (*DISTRICTS[key], " ".join(seq).title() + ", Manila")
    town = area = None  # town: (in the province given, place)
    qualifiers = set()
    named = [f[3][4] for f in found.values() if f[3] and f[3][4:]]  # the codes of the provinces the text names
    for i, (end, key, t, a) in sorted(found.items()):
        if i in qualifiers:
            continue
        q = found.get(end, (0, "", None, None))[3]
        if t and q and q[4:] and key not in provinces:  # "Pilar, Bohol": the Pilar in Bohol, else Bohol itself
            qualifiers.add(end)
            t = _local.get((key, q[4]))
            area = area if t else max(area or q, q)
        near = home and key != province.lower() and _local.get((key, home[0]))  # "Rizal" in Palawan's paper is its town
        if a and not near and (not t or t[0] < BIG_CITY):
            area = max(area or a, a)
        elif t or near:
            t = near or next((_local[key, c] for c in named if (key, c) in _local), t)
            town = max(town or (False, t), (bool(near), t))
    town = town and town[1]
    if district and (not town or town[3] == "Manila"):
        return district[0], district[1], "name", district[2]
    if town:
        return town[1], town[2], "name", town[3]
    return (area[1], area[2], "area", area[3]) if area else None
