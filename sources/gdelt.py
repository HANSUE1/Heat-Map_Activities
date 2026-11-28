"""GDELT news events: live 2.0 export files (15-min) and 1.0 daily files for history."""
import csv
import io
import re
import urllib.error
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from .common import get, ts

# CAMEO root event codes in GDELT. Root 18 (assault) is split by sub-code in gdelt_category.
GDELT_CATS = {
    "14": "civil.protest",
    "19": "conflict.armed",
    "20": "conflict.mass_violence",
}


GDELT_ASSAULT = (  # CAMEO 18x sub-codes; anything else under 18 stays crime.violent
    ("181", "crime.kidnapping"),  # abduct, hijack, take hostage
    ("1821", "crime.sexual"),
    ("1823", "crime.homicide"),   # kill by physical assault
    ("183", "crime.bombing"),     # suicide, car and other non-military bombing
    ("185", "crime.homicide"),    # attempted assassination
    ("186", "crime.homicide"),    # assassinate
)


def headline(url):
    """News URLs usually end in a headline slug: '/2026/11/police-arrest-two-after-stabbing.html' -> 'Police arrest two after stabbing'."""
    seg = max(urlparse(url or "").path.split("/"), key=len, default="")
    words = [w for w in re.split(r"[-_+.]+", re.sub(r"\.\w{2,5}$", "", seg)) if w and not w.isdigit()]
    return " ".join(words).capitalize() if len(words) >= 4 else None  # shorter slugs are usually ids, not headlines


def gdelt_category(root, code):
    if root == "18":
        return next((cat for prefix, cat in GDELT_ASSAULT if code.startswith(prefix)), "crime.violent")
    if code.startswith("173"):  # coerce > arrest, detain or charge with legal action
        return "crime.arrest"
    return GDELT_CATS.get(root)


# Column numbers of the fields used. GDELT 2.0 export files have 61 columns; 1.0 daily files (history) have 58.
GDELT2 = {"geo": 51, "place": 52, "lat": 56, "lng": 57, "time": 59, "url": 60, "fmt": "%Y%m%d%H%M%S", "min_articles": 0}


# shortcut: history keeps events covered by 10+ articles only, else one day adds ~30k rows; lower it if you want more
# time = DATEADDED (the day it was reported), not SQLDATE (the day the article talks about, often years earlier)
GDELT1 = {"geo": 49, "place": 50, "lat": 53, "lng": 54, "time": 56, "url": 57, "fmt": "%Y%m%d", "min_articles": 10}


def parse_gdelt_row(r, c=GDELT2):
    """One tab-separated row of a GDELT export file."""
    cat = gdelt_category(r[28], r[26])
    # ActionGeo_Type 0 = none, 1 = country centroid: drop, they pile into fake national hotspots.
    if not cat or r[c["geo"]] in ("0", "1") or not r[c["lat"]] or not r[c["lng"]] or int(r[33] or 0) < c["min_articles"]:
        return None
    return {
        "source": "gdelt", "source_id": r[0], "category": cat,
        "event_time": ts(datetime.strptime(r[c["time"]], c["fmt"]).replace(tzinfo=timezone.utc)),
        "lat": float(r[c["lat"]]), "lng": float(r[c["lng"]]), "title": headline(r[c["url"]]) or r[c["place"]],
        "detail": r[c["place"]], "url": r[c["url"]],
    }


GDELT = "https://data.gdeltproject.org/gdeltv2/"


# English stream, plus the translingual stream: news in 65 other languages, machine-translated by GDELT
GDELT_FEEDS = (("lastupdate.txt", ".export.CSV.zip"), ("lastupdate-translation.txt", ".translation.export.CSV.zip"))


def _gdelt_file(name, base=GDELT, cols=GDELT2):
    try:
        data = get(base + name)
    except urllib.error.HTTPError:
        return []  # GDELT occasionally skips a 15-min slot
    z = zipfile.ZipFile(io.BytesIO(data))
    text = io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8", errors="replace")
    rows = (parse_gdelt_row(r, cols) for r in csv.reader(text, delimiter="\t") if len(r) > cols["url"])
    return [r for r in rows if r]


GDELT1_START = datetime(2013, 4, 1, tzinfo=timezone.utc)  # first daily 1.0 file with source URLs


def fetch_gdelt_days(start, end):
    """History from GDELT 1.0 daily files (~10 MB download per day). Older monthly/yearly files have no URLs: skipped."""
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    names = [f"{d:%Y%m%d}.export.CSV.zip" for d in days if d >= GDELT1_START]
    with ThreadPoolExecutor(4) as pool:
        rows = [row for rows in pool.map(lambda n: _gdelt_file(n, "https://data.gdeltproject.org/events/", GDELT1), names)
                for row in rows]
    # one article is often coded as several events: keep one per article and category (~4.5k a day instead of ~6k)
    return list({(r["url"], r["category"]): r for r in rows}.values())


def fetch_gdelt(hours):
    names = []
    for feed, suffix in GDELT_FEEDS:
        latest = get(GDELT + feed).split()[2].decode()
        t = datetime.strptime(latest.rsplit("/", 1)[1][:14], "%Y%m%d%H%M%S")
        names += [f"{t - timedelta(minutes=15 * i):%Y%m%d%H%M%S}{suffix}" for i in range(hours * 4)]
    with ThreadPoolExecutor(8) as pool:
        return [row for rows in pool.map(_gdelt_file, names) for row in rows]
