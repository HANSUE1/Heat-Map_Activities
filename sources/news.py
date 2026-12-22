"""News headlines: Google News RSS search and outlet RSS/Atom feeds, placed by the city they name."""
import re
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

from .common import Partial, dedup, get, strip_html, ts
from .keywords import NEWS_WORDS, news_category
from .places import locate, within

# Google News search, Philippines edition: one query per kind (disasters, unrest and conflict, crime), ~100 newest items
# each, limited to stories that mention the Philippines.
GNEWS_EDITIONS = ("PH",)
# Pages Google News lists as outlets: a news page's repost of its own story, the post text as the headline
SOCIAL_OUTLETS = {"Facebook", "YouTube", "Instagram", "TikTok", "X", "Threads"}


# Philippine outlet feeds read directly: key (stored as source "rss-<key>") -> (outlet name, URL).
# Each stands alone: a dead URL is logged, the rest still load. Add any RSS/Atom feed here.
NEWS_FEEDS = {
    # Rappler's front-page feed is mostly opinion and lifestyle (0 of 10 placed when checked); its news section moved from
    # /nation/ (frozen since 8 Dec 2026) to /philippines/
    "rappler": ("Rappler", "https://www.rappler.com/philippines/feed/"),
    "inquirer": ("Inquirer", "https://newsinfo.inquirer.net/feed"),
    "inquirer-regions": ("Inquirer Regions", "https://newsinfo.inquirer.net/category/inquirer-headlines/regions/feed"),
    "gma": ("GMA News", "https://data.gmanetwork.com/gno/rss/news/feed.xml"),
    "gma/regions": ("GMA News", "https://data.gmanetwork.com/gno/rss/news/regions/feed.xml"),  # same source: links dedup
    "gma/nation": ("GMA News", "https://data.gmanetwork.com/gno/rss/news/nation/feed.xml"),
    "abscbn": ("ABS-CBN News", "https://www.abs-cbn.com/rss/mobile/latest-news"),  # title-only items; the old news.abs-cbn.com host 403s
    "manilabulletin": ("Manila Bulletin", "https://mb.com.ph/rss/news"),
    "ptv": ("PTV News", "https://ptvnews.ph/feed/"),
    "bworld": ("BusinessWorld", "https://www.bworldonline.com/feed/"),
    "politiko": ("Politiko", "https://politiko.com.ph/feed/"),
    # Tagalog tabloids: crime and local incidents the broadsheets skip
    "abante": ("Abante", "https://www.abante.com.ph/feed/"),
    "bandera": ("Bandera", "https://bandera.inquirer.net/feed"),
    "philstar": ("Philstar", "https://www.philstar.com/rss/headlines"),
    "philstar/nation": ("Philstar", "https://www.philstar.com/rss/nation"),
    "manilatimes": ("Manila Times", "https://www.manilatimes.net/news/feed/"),
    "mindanews": ("MindaNews", "https://www.mindanews.com/feed/"),
    "interaksyon": ("Interaksyon", "https://interaksyon.philstar.com/feed/"),
    "bomboradyo": ("Bombo Radyo", "https://www.bomboradyo.com/feed/"),
    # regional papers: the Visayas, Mindanao and the Cordillera, which the Manila outlets rarely cover
    "freeman": ("The Freeman", "https://www.philstar.com/rss/the-freeman"),  # Cebu
    "sunstar": ("SunStar", "https://www.sunstar.com.ph/feed"),
    "cebudailynews": ("Cebu Daily News", "https://cebudailynews.inquirer.net/feed"),
    "palawannews": ("Palawan News", "https://palawan-news.com/feed/"),
    "panaynews": ("Panay News", "https://www.panaynews.net/feed/"),  # Iloilo, Negros
    "leytesamar": ("Leyte Samar Daily Express", "https://leytesamardailynews.com/feed/"),
    "edgedavao": ("Edge Davao", "https://edgedavao.net/feed/"),
    "mindanaotimes": ("Mindanao Times", "https://mindanaotimes.com.ph/feed/"),
    "baguioherald": ("Baguio Herald Express", "https://baguioheraldexpressonline.com/feed/"),
}

# "MANILA, Philippines —" opens every national-desk story (Inquirer, Panay News...): it says where the desk is, not where
# it happened, and it put national politics on Manila. A regional dateline ("LUNA, Apayao —") is where the reporter filed.
# The name may carry its province, "Philippines" and the agency: "GLAN, Sarangani (MindaNews / 8 December 2026) —",
# "(UPDATE) MANILA, Philippines —", "Cebu City, Philippines —".
DATELINE = re.compile(r"^(?:\([^)]*\)\s*)?((?:[A-ZÑ][A-ZÑ .'-]*[A-ZÑ](?:,\s*\w[\w .]*?){0,4})|[A-Z][\w ]*?, Philippines)"
                      r"(?:\s*\([^)]*\))?(?:\s*[—–]|\s+-{1,2})\s*")
# "The post <title> appeared first on PALAWAN NEWS." ends a WordPress summary: it put national stories on Palawan and Davao
FOOTER = re.compile(r"\s*The post (?:(?!The post ).)*appeared first on .*", re.S)
# A national story or a column says nothing about the place its writer filed from ("DAVAO CITY (MindaNews) — The Senate...")
NATIONAL_STORY = re.compile(r"\b(impeach\w*|senator-judges?|VP|Vice President|Sara|SC|Supreme Court)\b", re.I)
# Regional papers say "Taytay" for the one in their own province: source -> that province
HOMES = {"rss-palawannews": "Palawan", "rss-panaynews": "Iloilo", "rss-freeman": "Cebu", "rss-cebudailynews": "Cebu",
         "rss-leytesamar": "Leyte", "rss-baguioherald": "Benguet"}
NATIONAL_DESKS = {"MANILA", "METRO MANILA"}

# A headline that names no place, from the stored feeds of 8 Dec 2026: half are national news (the Senate, DOH, Marcos),
# the rest world news, opinion columns, and regional papers' local stories. Each goes where it belongs:
# - opinion and columns: dropped, they are not events
# - world news: dropped, it is not the Philippines'
# - everything else, national or a regional paper's own story: the Nationwide shelf, stored at NATIONWIDE with located
#   'country'. The map keeps these off the heat and the dots (a pile at one point would be a false hotspot) and lists
#   them on their own. No report is pinned on a place it does not name (a paper's home city was, until Dec 2026).
NATIONWIDE = (12.8797, 121.774, "country", "Nationwide")  # the country's centre; never drawn, only stored
OPINION = re.compile(r"^(EDITORIAL|COMMENTARY|OPINION|COLUMN|REFLECTIONS)\b|^[A-Z0-9 ’'&.,-]{4,}\s*\|")
OPINION_URL = re.compile(r"/(opinion|mindaviews|editorial|columns?)/", re.I)
# Names only the Philippines uses: national even beside a foreign one ("Philippines, Vietnam forging logistics deal")
NATIONAL = re.compile(r"\b(Philippines?|Filipinos?|Pinoys?|Pilipinas|PH|Marcos|PBBM|Duterte|FPRRD|Malaca[ñn]ang|"
                      r"Comelec|PNP|NDRRMC|PAGASA|Phivolcs|DOH|DPWH|DILG|DepEd|CHED|DSWD|DOLE|DOTr|DTI|DOJ|DND|DFA|"
                      r"BSP|BIR|LTO|LTFRB|MMDA|NCRPO|NBI|BFP|AFP|Meralco|OFWs?|CBCP|NTF-ELCAC)\b")
# Institutions every country has: national only when no foreign place is named ("Senate OKs budget", not "US Senate")
INSTITUTIONS = re.compile(r"\b(Senate|Senators?|Sen\.|House|Congress|Speaker|Ombudsman|Supreme Court|Palace|VP|"
                          r"Vice President|Cabinet|ERC|ICC)\b")
# shortcut: the countries, capitals and people world news names most in Philippine feeds; extend when world news
# lands on the Nationwide shelf. Not "Hindi": it is also Tagalog for "not", and dropped Tagalog news
FOREIGN = re.compile(r"\b(U\.?S\.?A?|America[ns]?|Amerika|Washington|Trump|Biden|Canada|Mexico|Brazil|Chile|Argentina|"
                     r"Peru|Colombia|Venezuela|ICE|TX|Texas|Ohio|California|Florida|New York|Chicago|Hawaii|Hondura[ns]|UK|U\.K\.|Britain|British|"
                     r"England|London|France|French|Paris|Germany|"
                     r"German|Italy|Italian|Spain|Spanish|Netherlands|Dutch|Europe|European|EU|NATO|Vatican|Pope|"
                     r"Ukraine|Russia|Russian|Putin|Zelensky|Israel|Israeli|Gaza|Hamas|Palestin\w*|Iran|Iraq|Syria|"
                     r"Lebanon|Yemen|Saudi|Qatar|UAE|Dubai|Egypt|Nigeria|Sudan|Kenya|Africa|African|India|Pakistan|"
                     r"Bangladesh|Afghanistan|China|Chinese|Tsina|Beijing|Xi|Hong Kong|Taiwan|Japan|Japanese|Tokyo|"
                     r"Korea|Korean|Seoul|Vietnam|Thailand|Bangkok|Indonesia|Jakarta|Malaysia|Singapore|Myanmar|"
                     r"Cambodia|Australia|Australian|New Zealand|Hollywood|Bollywood|Telugu|Tamil|Olympics?|Golden Globes?|Oscars?|"
                     r"San Diego|San Francisco|UC Santa Cruz)\b")
# Feeds that write local time with a UTC label ("+0000"): key -> their real UTC offset in hours.
LOCAL_AS_UTC = {"inquirer": 8, "inquirer-regions": 8, "leytesamar": 8, "bandera": 8, "cebudailynews": 8}


def parse_feed(xml, local_as_utc=0):
    """RSS 2.0, RSS 1.0 (RDF) or Atom -> (title, link, utc time, summary). Namespaces are ignored.
    local_as_utc: hours to take off times the feed labels UTC but writes in its own time zone."""
    def text(el, *names):
        for c in el:
            if c.tag.rsplit("}", 1)[-1] in names:
                return (c.text or c.get("href") or "").strip()
        return ""
    for el in ET.fromstring(xml).iter():
        if el.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        when = text(el, "pubDate", "date", "published", "updated")
        try:
            t = (parsedate_to_datetime(re.sub(r"([+-]\d\d):(\d\d)$", r"\1\2", when))  # it reads RFC 822 "+09:00" as no zone
                 if not when[:4].isdigit() else datetime.fromisoformat(when.replace("Z", "+00:00")))  # ISO starts with the year; RFC 822 may skip the weekday
        except (TypeError, ValueError):
            continue
        yield text(el, "title"), text(el, "link", "guid"), ts(t - timedelta(hours=local_as_utc)), strip_html(text(el, "description", "summary"))


def place_of(title, summary, source=None):
    """locate() for a headline: a town its title names first ("shabu in Batangas City", filed from Lucena, is
    Batangas), else a regional dateline, else the biggest place the title and summary name.
    A national desk's dateline is skipped, so a story that names no other place is None."""
    home, summary = HOMES.get(source), FOOTER.sub("", summary or "")
    loc = locate(title, province=home)
    if loc and loc[2] == "name":  # the text may name its district: "Fire in Manila" ... "in Tondo, Manila"
        whole = locate(f"{title}. {summary}", province=home)
        # ... or its province: "Fire in Taytay" ... "Taytay, Palawan"
        # a point from coordinates in the summary has no place name (None): keep the town
        return whole if whole and whole[3] and (whole[3] == loc[3] or whole[3].endswith(", " + loc[3])) else loc
    m = DATELINE.match(summary)
    summary = summary[m.end():] if m else summary
    province = loc[3] if loc and loc[2] == "area" else home
    whole = locate(f"{title}. {summary}", province=province)
    # a town of the title's province beats a dateline from the next one ("Landslide in Catanduanes", "LEGAZPI CITY —")
    if province and whole and whole[2] == "name" and within(whole[3], province):
        return whole
    if m and not (NATIONAL_STORY.search(title) or OPINION.search(title)):
        loc = m[1].split(",")[0].upper() not in NATIONAL_DESKS and locate(m[1].title())
        if loc:
            return loc
    return whole


def unplaced(link, title, summary):
    """Where a headline that names no place goes (see NATIONWIDE above): the Nationwide shelf, or nowhere (None)."""
    text = f"{title} {summary}"
    if OPINION.search(title) or OPINION_URL.search(link or ""):
        return None
    if NATIONAL.search(text) or (INSTITUTIONS.search(text) and not FOREIGN.search(text)):
        return NATIONWIDE
    return None if FOREIGN.search(text) else NATIONWIDE


def parse_news(xml, source, outlet_name=None, local_as_utc=0):
    for title, link, when, summary in parse_feed(xml, local_as_utc):
        title = " ".join(title.split())
        outlet = None
        if source == "google-news":
            if " - " in title:  # Google titles end in " - Outlet"
                title, outlet = title.rsplit(" - ", 1)
            if outlet in SOCIAL_OUTLETS:
                continue
            summary = ""  # Google's description is the headline plus the outlet: "The Manila Times" would place it in Manila
        # Google lists one story per edition under different links, so its id is the headline plus outlet
        sid = f"{title}|{outlet}".lower() if source == "google-news" else link or title
        # placed from the text stored, no more: store.replace_all places it again from that text at each start, and a
        # place past the cut moved ~20 reports back and forth between every pull and every start
        title, summary = title[:200], summary[:600]
        cat = news_category(title, summary)
        if not cat:  # sport, showbiz, lifestyle, business: not what this map is for
            continue
        loc = place_of(title, summary, source) or unplaced(link, title, summary)
        if not loc:
            continue
        yield {"source": source, "source_id": sid,
               "category": cat, "event_time": when, "time_kind": "published",
               "lat": loc[0], "lng": loc[1], "located": loc[2], "place": loc[3], "title": title,
               "detail": summary if summary and summary != title else None,
               "actors": outlet or outlet_name or source.removeprefix("rss-").replace("-", " ").title(), "url": link}


def _gnews_url(path, edition, q=None):
    params = ({"q": q} if q else {}) | {"hl": "en-" + edition, "gl": edition, "ceid": edition + ":en"}
    return f"https://news.google.com/{path}?{urlencode(params)}"


def fetch_google_news(when, editions=GNEWS_EDITIONS, top=False, queries=()):
    """when: a Google date operator, 'when:7d' or 'after:2005-01-01 before:2005-02-01'.
    top: also read the edition's top stories and national section (all news, live only: they have no dates).
    queries: your own searches (SEARCH_QUERIES) in place of the crisis-word searches."""
    if not queries:
        topic = {"disaster": "disaster", "unrest": "unrest", "conflict": "unrest", "crime": "crime",
                 "health": "civic", "politics": "civic", "mobility": "civic"}  # topic -> search
        queries = []
        for kind in ("disaster", "unrest", "crime", "civic"):
            words = (f'"{w}"' if " " in w else w for w, c in NEWS_WORDS.items() if topic[c.split('.')[0]] == kind)
            queries.append(f"({' OR '.join(words)}) Philippines")
    urls = [_gnews_url("rss/search", ed, f"{q.strip()} {when}") for q in queries if q.strip() for ed in editions]
    if top:
        urls += [_gnews_url(path, ed) for path in ("rss", "rss/headlines/section/topic/NATION") for ed in editions]
    failed = []

    def page(url):  # one throttled or failed query must not drop the others
        try:
            return get(url)
        except Exception as e:
            failed.append(f"{type(e).__name__}: {e}")
            print(f"google-news: {failed[-1]}", file=sys.stderr)
            return None
    with ThreadPoolExecutor(4) as pool:
        pages = [p for p in pool.map(page, urls) if p]
    if not pages:
        raise RuntimeError("every Google News query failed")
    # Google's "when:7d" still returns stories weeks old; they would fill past days at every pull
    days = re.fullmatch(r"when:(\d+)d", when)
    oldest = ts(datetime.now(timezone.utc) - timedelta(days=int(days[1]) + 1)) if days else ""
    rows = dedup(r for p in pages for r in parse_news(p, "google-news") if r["event_time"] >= oldest)
    if failed and not days:  # a past month is fetched once; a live pull asks again in minutes
        raise Partial(rows, f"{len(failed)} of {len(urls)} searches failed, {failed[0]}")
    return rows


def fetch_news_feeds():
    # a changing query string skips a CDN's stale copy: Bombo Radyo's served a feed frozen for a week, and ignores
    # Cache-Control: no-cache. Every feed here accepts the extra parameter.
    bust = f"nocache={int(time.time())}"
    failed = []

    def feed(item):
        name, (outlet, url) = item
        try:  # one dead feed must not drop the others
            rows = list(parse_news(get(f"{url}{'&' if '?' in url else '?'}{bust}", tries=1), f"rss-{name.split('/')[0]}", outlet, LOCAL_AS_UTC.get(name, 0)))
            if not rows:  # a feed that loads but places nothing looks healthy in the Sources tab: say so in the log
                print(f"news-feeds: {name} placed no items", file=sys.stderr)
            return rows
        except Exception as e:
            failed.append(f"{type(e).__name__}: {e}")
            print(f"news-feeds: {name} failed, {failed[-1]}", file=sys.stderr)
            return []
    with ThreadPoolExecutor(8) as pool:  # in parallel: one stalled feed must not hold the others
        rows = dedup(r for rows in pool.map(feed, NEWS_FEEDS.items()) for r in rows)
    if len(failed) == len(NEWS_FEEDS):  # offline: not "ok, 0 events"
        raise RuntimeError(f"every outlet feed failed, {failed[0]}")
    return rows
