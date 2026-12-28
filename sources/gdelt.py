"""GDELT news events: live 2.0 export files (15-min) and 1.0 daily files for history."""
import csv
import io
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from urllib.parse import unquote, urlparse

from .common import Partial, get, noon, ts
from .news import file_headline

# CAMEO event codes read: protest, assault, fighting, mass violence, and arrest or charges. They only pick the articles:
# the headline in the link files and places each one (confirmed)
CODES = ("14", "173", "18", "19", "20")


def headline(url):
    """News URLs usually end in a headline slug: '/2026/11/police-arrest-two-after-stabbing.html' -> 'Police arrest two after stabbing'."""
    seg = max(urlparse(url or "").path.split("/"), key=len, default="")
    words = [w for w in re.split(r"[-_+.\s]+", unquote(re.sub(r"\.\w{2,5}$", "", seg)))
             if w and (not w.isdigit() or re.fullmatch(r"\d{1,3}|(?:19|20)\d\d", w))]  # a count or a year; longer is the page's id
    # shorter slugs are usually ids, not headlines
    return " ".join(words).capitalize() if sum(not w.isdigit() for w in words) >= 4 else None


# Column numbers that differ between the files. GDELT 2.0 export files have 61 columns; 1.0 daily files (history) 58.
# Both: 1 SQLDATE (the day the article says it happened), 6/16 actor names, 25 IsRootEvent, 26 event code,
# 32 NumSources, 33 NumArticles. time = DATEADDED (when GDELT read the article).
GDELT2 = {"geo": 51, "place": 52, "lat": 56, "lng": 57, "time": 59, "url": 60, "fmt": "%Y%m%d%H%M%S", "min_articles": 0}
# shortcut: history keeps events covered by 10+ articles only, else one day adds ~30k rows; lower it if you want more
GDELT1 = {"geo": 49, "place": 50, "lat": 53, "lng": 54, "time": 56, "url": 57, "fmt": "%Y%m%d", "min_articles": 10}
LOOKBACK_DAYS = 7  # an article about something older than this is a look back, not a current event
# Villages GDELT's geocoder finds in national words: "Philippine" (Benguet) for the adjective, "Malaca" (Pangasinan) for
# Malacañang. Measured on the store of 13 Dec 2026: 119 of 536 GDELT rows, two false hotspots of national news.
FALSE_PLACES = ("Philippine,", "Malaca,")


def misplaced(place):
    """True for a GDELT place that is not a real Philippine spot: a false village above, or another country's land or
    sea that falls inside the region box (Labuan, "South China Sea, Brunei" at PAR's corner)."""
    return not (place or "").endswith(", Philippines") or place.startswith(FALSE_PLACES)


def parse_gdelt_row(r, c=GDELT2):
    """One tab-separated row of a GDELT export file, still without a category and a place (confirmed), or None."""
    # ActionGeo_Type 0 = none, 1 = country centroid: drop, they pile into fake national hotspots.
    # IsRootEvent 0: a side event coded from a later paragraph, where most miscoding happens.
    if (not r[26].startswith(CODES) or r[c["geo"]] in ("0", "1") or not r[c["lat"]] or not r[c["lng"]] or r[25] == "0"
            or int(r[33] or 0) < c["min_articles"] or misplaced(r[c["place"]])):
        return None
    added = datetime.strptime(r[c["time"]], c["fmt"]).replace(tzinfo=timezone.utc)
    happened = datetime.strptime(r[1], "%Y%m%d").replace(tzinfo=timezone.utc)
    if (added - happened).days > LOOKBACK_DAYS:
        return None
    exact = c["fmt"].endswith("%H%M%S")
    actors = " → ".join(a.title() for a in (r[6], r[16]) if a)
    return {
        "source": "gdelt", "source_id": r[0],
        "event_time": ts(added) if exact else noon(added), "time_precision": "exact" if exact else "day",
        "time_kind": "reported", "country": "Philippines",  # misplaced() dropped the rest
        "severity": f"{r[33]} articles, {r[32]} sources", "actors": actors or None,
        "url": r[c["url"]],
    }


def confirmed(r):
    """The row filed and placed by its article's own headline, or None when that reports no bad event or names no
    Philippine place. GDELT's codes and places are guesses from the whole text: of 619 stored articles, 49
    passed on 24 Dec 2026 ("Legal group seeks copy of ethics complaint" was an armed clash in Quezon City)."""
    title = headline(r["url"])
    filed = title and file_headline("gdelt", None, r["url"], title.title(), "")  # a link has no capitals: places need them
    if not filed or filed[1][2] == "country":
        return None
    cat, loc = filed
    return {**r, "category": cat, "lat": loc[0], "lng": loc[1], "located": loc[2], "place": loc[3], "title": title}


GDELT = "https://data.gdeltproject.org/gdeltv2/"


# English stream, plus the translingual stream: news in 65 other languages, machine-translated by GDELT
GDELT_FEEDS = (("lastupdate.txt", ".export.CSV.zip"), ("lastupdate-translation.txt", ".translation.export.CSV.zip"))


def _gdelt_file(name, base=GDELT, cols=GDELT2, failed=None):
    """The rows of one file, none if it cannot be read. failed, when given, collects the files a later try could still
    get: not a 404 or a broken zip, which stay that way."""
    try:
        z = zipfile.ZipFile(io.BytesIO(get(base + name)))
    except zipfile.BadZipFile:
        return []
    # OSError: a 404, and a timeout or reset that outlived get()'s retries; HTTPException: a body cut short
    except (OSError, HTTPException) as e:
        if failed is not None and getattr(e, "code", None) != 404:
            failed.append(f"{name}: {type(e).__name__}: {e}")
        return []  # GDELT occasionally skips a 15-min slot or serves a truncated file; one must not sink the other 671
    text = io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8", errors="replace")
    rows = (parse_gdelt_row(r, cols) for r in csv.reader(text, delimiter="\t", quoting=csv.QUOTE_NONE) if len(r) > cols["url"])
    return [r for r in rows if r]


GDELT1_START = datetime(2013, 4, 1, tzinfo=timezone.utc)  # first daily 1.0 file with source URLs


def fetch_gdelt_days(start, end):
    """History from GDELT 1.0 daily files (~10 MB download per day). Older monthly/yearly files have no URLs: skipped."""
    days = [start + timedelta(days=i) for i in range((end - start).days)]
    names = [f"{d:%Y%m%d}.export.CSV.zip" for d in days if d >= GDELT1_START]
    failed = []
    with ThreadPoolExecutor(4) as pool:
        rows = [row for rows in pool.map(lambda n: _gdelt_file(n, "https://data.gdeltproject.org/events/", GDELT1, failed), names)
                for row in rows]
    rows = one_per_article(rows)
    if failed:
        raise Partial(rows, f"{len(failed)} of {len(names)} days failed, {failed[0]}")
    return rows


def fetch_gdelt(hours):
    names = []
    for feed, suffix in GDELT_FEEDS:
        latest = get(GDELT + feed).split()[2].decode()
        t = datetime.strptime(latest.rsplit("/", 1)[1][:14], "%Y%m%d%H%M%S")
        names += [f"{t - timedelta(minutes=15 * i):%Y%m%d%H%M%S}{suffix}" for i in range(hours * 4)]
    failed = []
    with ThreadPoolExecutor(8) as pool:
        rows = one_per_article([row for rows in pool.map(lambda n: _gdelt_file(n, failed=failed), names) for row in rows])
    if failed:  # else a pull that got nothing looks healthy in the Sources tab
        raise Partial(rows, f"{len(failed)} of {len(names)} files failed, {failed[0]}")
    return rows


def one_per_article(rows):
    """One article is often coded as several events: keep the best-covered one per article and category, once its headline
    confirms it."""
    best = {}
    for r in filter(None, map(confirmed, rows)):
        k = (r["url"], r["category"])
        if k not in best or int(r["severity"].split()[0]) > int(best[k]["severity"].split()[0]):
            best[k] = r
    return list(best.values())
