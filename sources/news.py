"""News headlines: Google News RSS search and outlet RSS/Atom feeds, placed by the city they name."""
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit
from urllib.robotparser import RobotFileParser

from .common import UA, Partial, dedup, get, strip_html, ts
from .keywords import HARM, NEWS_WORDS, news_category
from .places import SPOTS, in_barangay, locate, within

# Google News search, Philippines edition: one query per kind (disasters, unrest and conflict, crime), ~100 newest items
# each, limited to stories that mention the Philippines.
GNEWS_EDITIONS = ("PH",)
# Pages Google News lists as outlets: a news page's repost of its own story, the post text as the headline
SOCIAL_OUTLETS = {"Facebook", "YouTube", "Instagram", "TikTok", "X", "Threads", "Reddit"}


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
    # found and tested on 23 Dec 2026: crime and accident sections, provincial papers and radio stations. Each still had
    # stories to give after the bad-news filter
    "inquirer/latest": ("Inquirer", "https://newsinfo.inquirer.net/category/latest-stories/feed"),
    "inquirer-regions/crime": ("Inquirer Regions", "https://newsinfo.inquirer.net/tag/crime/feed"),
    "gma/metro": ("GMA News", "https://data.gmanetwork.com/gno/rss/news/metro/feed.xml"),
    "gma/ulatfilipino": ("GMA News", "https://data.gmanetwork.com/gno/rss/news/ulatfilipino/feed.xml"),
    "rappler/luzon": ("Rappler", "https://www.rappler.com/philippines/luzon/feed/"),
    "rappler/visayas": ("Rappler", "https://www.rappler.com/philippines/visayas/feed/"),
    "rappler/mindanao": ("Rappler", "https://www.rappler.com/philippines/mindanao/feed/"),
    "rappler/metro-manila": ("Rappler", "https://www.rappler.com/philippines/metro-manila/feed/"),
    "sunstar/stories": ("SunStar", "https://www.sunstar.com.ph/stories.rss"),
    "freeman/cebu-news": ("The Freeman", "https://www.philstar.com/rss/the-freeman/cebu-news"),
    "banat": ("Banat News", "https://www.philstar.com/rss/banat"),  # Cebuano
    "pangmasa": ("Pang-Masa", "https://www.philstar.com/rss/pang-masa"),
    "bulgar": ("Bulgar", "https://www.bulgaronline.com/blog-feed.xml"),
    "journal": ("Journal News", "https://journalnews.com.ph/feed/"),
    "brigada": ("Brigada News", "https://www.brigadanews.ph/feed/"),
    "dailyguardian": ("Daily Guardian", "https://www.dailyguardian.com.ph/feed/"),  # Iloilo
    "visayandailystar": ("Visayan Daily Star", "https://visayandailystar.com/feed/"),  # Bacolod
    "newsline": ("Newsline Philippines", "https://www.newsline.ph/feed/"),  # Davao
    "davaotoday": ("Davao Today", "https://www.davaotoday.com/feed/"),
    "punto": ("Punto! Central Luzon", "https://www.punto.com.ph/feed/"),  # Pampanga
    "bicolmail": ("Bicol Mail", "https://www.bicolmail.net/feed/"),
    "bicolpolitiko": ("Politiko Bicol", "https://bicol.politiko.com.ph/feed/"),
    "bombo-dagupan": ("Bombo Radyo Dagupan", "https://dagupan.bomboradyo.com/feed/"),
    "bombo-laoag": ("Bombo Radyo Laoag", "https://laoag.bomboradyo.com/feed/"),
    "bombo-legazpi": ("Bombo Radyo Legazpi", "https://legazpi.bomboradyo.com/feed/"),
    "bombo-naga": ("Bombo Radyo Naga", "https://naga.bomboradyo.com/feed/"),
    "bombo-iloilo": ("Bombo Radyo Iloilo", "https://iloilo.bomboradyo.com/feed/"),
    "bombo-cebu": ("Bombo Radyo Cebu", "https://cebu.bomboradyo.com/feed/"),
    "bombo-cdo": ("Bombo Radyo Cagayan de Oro", "https://cdo.bomboradyo.com/feed/"),
    "bombo-gensan": ("Bombo Radyo GenSan", "https://gensan.bomboradyo.com/feed/"),
    "dromic": ("DSWD DROMIC", "https://dromic.dswd.gov.ph/feed/"),  # the social welfare department's disaster reports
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
         "rss-leytesamar": "Leyte", "rss-baguioherald": "Benguet", "rss-dailyguardian": "Iloilo", "rss-banat": "Cebu",
         # SunStar's city editions, told apart by the link
         "rss-sunstar/cebu": "Cebu", "rss-sunstar/superbalita-cebu": "Cebu", "rss-sunstar/pampanga": "Pampanga",
         "rss-sunstar/davao": "Davao del Sur", "rss-sunstar/baguio": "Benguet", "rss-sunstar/bacolod": "Negros Occidental",
         "rss-visayandailystar": "Negros Occidental", "rss-punto": "Pampanga", "rss-bicolmail": "Camarines Sur",
         "rss-bombo-dagupan": "Pangasinan", "rss-bombo-laoag": "Ilocos Norte", "rss-bombo-legazpi": "Albay",
         "rss-bombo-naga": "Camarines Sur", "rss-bombo-iloilo": "Iloilo", "rss-bombo-cebu": "Cebu",
         "rss-bombo-cdo": "Misamis Oriental", "rss-bombo-gensan": "South Cotabato"}
# The same papers' stories in Google News, which gives the outlet's name
PAPERS = {outlet: f"rss-{key.split('/')[0]}" for key, (outlet, _) in NEWS_FEEDS.items()}
# A story told in the Senate, the courts or the Palace: the towns its text names are where people come from, not where
# anything happened. Only its headline places it
CAPITAL_STORY = re.compile(r"\b(Senat\w*|Palace|Malaca[ñn]ang|Sandiganbayan|Ombudsman|Upsilon|DOJ|DFA|DILG chief)\b|" + NATIONAL_STORY.pattern, re.I)
# Where someone lives is not where it happened: "former Dalaguete mayor ..., a resident of Barangay Pardo, Cebu City"
HOME_TOWN = re.compile(r"\bEmbassy in Manila\b|\b(?:residents?|natives?) of (?:[A-Z][\w.-]*(?:,? (?:de|del|la) |, | )?){1,8}")
CLAUSE = re.compile(r"(?<=[.!?])\s+|,?\s+(?:with|while|when|where|after|before)\s+")
NATIONAL_DESKS = {"MANILA", "METRO MANILA"}

# A headline that names no place, from the stored feeds of 8 Dec 2026: half are national news (the Senate, DOH, Marcos),
# the rest world news, opinion columns, and regional papers' local stories. Each goes where it belongs:
# - opinion and columns: dropped, they are not events
# - world news: dropped, it is not the Philippines'
# - everything else, national or a regional paper's own story: the Nationwide shelf, stored at NATIONWIDE with located
#   'country'. The map keeps these off the heat and the dots (a pile at one point would be a false hotspot) and lists
#   them on their own. No report is pinned on a place it does not name (a paper's home city was, until Dec 2026).
NATIONWIDE = (12.8797, 121.774, "country", "Nationwide")  # the country's centre; never drawn, only stored
OPINION = re.compile(r"^\W*(?i:RAPPLER (?:TALK|RECAP)|EDITORIAL|EDITORYAL|COMMENTARY|OPINION|COLUMN|REFLECTIONS|REMEMBERING|NABULGAR|INQTODAY|EXPLAINER|FACT[- ]CHECK|LOOK BACK|ANALYSIS|"
                     r"VANTAGE POINT|MIND THE GAP|PODCAST|QUIZ)\b|^[A-Z0-9 ’'&.,-]{4,}\s*\|")
# The section an outlet files a story under, from its link: columns, sport, showbiz, business and world news
OTHER_SECTION = re.compile(r"/(opinion|mindaviews|editorial|columns?|voices|thought-leaders|fact-check|photo-of-the-day|obituary|spotlight|"
                           r"sports?|basketball|volleyball|palaro|entertainment|showbiz|chika|celebrities|lifestyle|hobbies-interests|trends-spotlights|"
                           r"(?:cebu-)?business|agribusiness|competitive-edge|banking-finance|the-economy|economy|trade-industry|the-stock-market|"
                           r"corporate|technology|scitech|world|foreign|global)/|//(?:sports|entertainment|lifestyle|business|globalnation|bandera)\.", re.I)
# A site that turns every small quake into a headline ("Weak mag. 2.1 earthquake - ..."): USGS and EMSC give those first-hand,
# at their exact points
QUAKE_BOT = re.compile(r"^(?:Minor|Weak|Light|Moderate|Strong|Major) mag\. \d|^M ?\d\.\d earthquake strikes")
# Google News lists world outlets even in its Philippine edition: "Lake Cumberland reports first measles cases". A headline
# from an outlet that is not one of these must name the Philippines, or a place only it has.
PH_OUTLET = re.compile(r"philippin|filipin|pinoy|\bPH\b|\.ph\b|inquirer|\bINQ|philstar|tribune|GMA|manila|ABS-CBN|rappler|"
                       r"business ?(?:mirror|world)|sunstar|politiko|panay|cebu|davao|mindanao|mindanews|visaya|baguio|cordillera|"
                       r"palawan|iloilo|negros|bicol|zamboanga|bohol|leyte|pampanga|brigada|bombo|DZRH|RMN|\bPTV|remate|abante|bulgar|"
                       r"bilyonaryo|nacionale|interaksyon|VERA Files|BARMM|CBCP|PNA\b|PIA\b|edge davao|untv|one ?news|news5", re.I)
FOREIGN_TRIBUNE = re.compile(r"(?:Assam|Chicago|Express|Star|Herald|Bay) Tribune|Tribune (?:India|Pakistan)", re.I)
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
                     r"Bangladesh|Congo|Afghanistan|China|Chinese|Tsina|Beijing|Xi|Hong Kong|Taiwan|Japan|Japanese|Tokyo|"
                     r"Korea|Korean|Seoul|Vietnam|Thailand|Bangkok|Indonesia|Jakarta|Malaysia|Singapore|Myanmar|"
                     r"Cambodia|Australia|Australian|New Zealand|Hollywood|Bollywood|Telugu|Tamil|Olympics?|Golden Globes?|Oscars?|"
                     r"Serbian?|Kosovo|Haiti|Ukrainian|Thai|Riyadh|Milwaukee|L\.A|Los Angeles|Kentucky|Virginia|Toronto|"
                     r"San Diego|San Francisco|UC Santa Cruz)\b")
# "landslide sa Peru", "OFW killed in Dubai": it happened there, whatever Philippine town the text goes on to name
ABROAD = re.compile(rf"\b(?:in|sa|at|near)\s+(?:the\s+)?{FOREIGN.pattern}")
GMA_STORY = re.compile(r"gmanetwork\.com/news/.*?/(\d{6,})/")
# Feeds that write local time with a UTC label ("+0000"): key -> their real UTC offset in hours.
LOCAL_AS_UTC = {"inquirer": 8, "inquirer/latest": 8, "inquirer-regions/crime": 8, "inquirer-regions": 8, "leytesamar": 8, "bandera": 8, "cebudailynews": 8}


def parse_feed(xml, local_as_utc=0):
    """RSS 2.0, RSS 1.0 (RDF) or Atom -> (title, link, utc time, summary). Namespaces are ignored.
    local_as_utc: hours to take off times the feed labels UTC but writes in its own time zone."""
    def text(el, *names):
        for c in el:
            if c.tag.rsplit("}", 1)[-1] in names and (value := (c.text or c.get("href") or "").strip()):
                return value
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
        yield text(el, "title"), text(el, "link") or text(el, "guid"), ts(t - timedelta(hours=local_as_utc)), max(
            strip_html(text(el, "description", "summary")), strip_html(text(el, "encoded")), key=len)  # content:encoded: the whole story


def place_of(title, summary, source=None):
    """town_of(), or the barangay in it that the text says it happened in."""
    text = HOME_TOWN.sub(" ", FOOTER.sub("", summary or ""))
    loc, titled = town_of(title, summary, source), locate(title, province=HOMES.get(source))
    if NATIONAL_STORY.search(title):
        return loc
    home = HOMES.get(source)
    return in_barangay(f"{title}. {text}", loc or home and (0, 0, "area", home), titled) or loc


def town_of(title, summary, source=None):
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
    summary = HOME_TOWN.sub(" ", summary)
    whole = locate(f"{title}. {summary}", province=province)
    # a town of the title's province beats a dateline from the next one ("Landslide in Catanduanes", "LEGAZPI CITY —")
    if loc and whole and whole[2] == "name" and within(whole[3], province):
        return whole
    # the headline's own province or volcano beats a dateline outside it: "Bukidnon woman survives gunshot" is filed from
    # Cagayan de Oro. A name only in the text ("Romblon turtles" ... "Araceli") does not move it either
    if loc and loc[3] != "Metro Manila":
        return loc
    if m and not (NATIONAL_STORY.search(title) or OPINION.search(title)):
        loc = m[1].split(",")[0].upper() not in NATIONAL_DESKS and locate(m[1].title())
        if loc:
            return loc
    # the first clause that names a place says where it happened: a bigger city further on is often the police office's
    places = (locate(f"{title}. {s}", province=province) for s in CLAUSE.split(summary))
    return whole and next(filter(None, places), whole)


def unplaced(title, summary):
    """Where a headline that names no place goes (see NATIONWIDE above): the Nationwide shelf, or nowhere (None)."""
    text = f"{title} {summary}"
    if NATIONAL.search(text) or (INSTITUTIONS.search(text) and not FOREIGN.search(text)):
        return NATIONWIDE
    return None if FOREIGN.search(text) else NATIONWIDE


def file_headline(source, outlet, link, title, summary):
    """(category, (lat, lng, located, place)) of a headline, or None when it is not Philippine bad news. The one rule for
    a pull (parse_news) and for the stored reports at each start (store.replace_all)."""
    if OPINION.search(title) or QUAKE_BOT.search(title) or OTHER_SECTION.search(link or ""):
        return None
    summary = "" if CAPITAL_STORY.search(title) else summary
    cat = news_category(title, summary)
    if not cat:
        return None
    if source.startswith("google-news") and (not PH_OUTLET.search(outlet or "") or FOREIGN_TRIBUNE.search(outlet)) and not (
            NATIONAL.search(title) or re.search(r"\b(Mindanao|Luzon|Visayas)\b", title) or (locate(title) and not FOREIGN.search(title))):
        return None
    edition = re.search(r"sunstar\.com\.ph/([\w-]+)/", link or "")
    paper = f"rss-sunstar/{edition[1]}" if edition else PAPERS.get(outlet) if source.startswith("google-news") else source
    loc = (None if ABROAD.search(title) and not locate(title) else place_of(title, summary, paper)) or unplaced(title, summary)
    return (cat, loc) if loc else None


def undated(source, when):
    """True when a feed's time is really just a date: midnight in Manila (Philstar and its papers stamp every story so), or
    in California, as Google News dates its older stories. when: UTC, in store format."""
    return when.endswith(" 16:00:00") or (source.startswith("google-news") and when.endswith((" 07:00:00", " 08:00:00")))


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
        if m := GMA_STORY.search(sid):  # one story, listed by several sections; also the key its rows have had all along
            sid = f"tag:gmanetwork.com:news_story-{m[1]}"
        # placed from the text stored, no more: store.replace_all places it again from that text at each start, and a
        # place past the cut moved ~20 reports back and forth between every pull and every start
        title, summary = title[:200], summary[:600]
        filed = file_headline(source, outlet, link, title, summary)
        if not filed:  # good news, sport, showbiz, business, world news: not what this map is for
            continue
        cat, loc = filed
        yield {"source": source, "source_id": sid,
               "category": cat, "event_time": when, "time_kind": "published",
               "time_precision": "day" if undated(source, when) else "exact",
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


# ---- the article itself, for a story whose feed names no place (ABS-CBN's gives titles only): its first lines mostly do
ARTICLES_PER_PULL = 40  # the rest wait for the next pull, minutes later
BOILERPLATE = re.compile(r"privacy policy|terms of use|all rights reserved|sign in|subscribe|newsletter|cookies|©|already have", re.I)
_robots = {}  # host -> its robots.txt rules, kept while the program runs


def article_lead(page):
    """The first 600 characters of a news page's story: its JSON-LD articleBody, else its paragraphs. '' when it has none."""
    def bodies(node):
        if isinstance(node, dict):
            if isinstance(node.get("articleBody"), str):
                yield node["articleBody"]
            node = list(node.values())
        if isinstance(node, list):
            for n in node:
                yield from bodies(n)
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            body = next(bodies(json.loads(block, strict=False)), "")
        except ValueError:
            continue
        if len(body) > 100:
            while (plain := strip_html(body)) != body:  # Inquirer's holds its HTML escaped several times over
                body = plain
            return body[:600]
    page = re.sub(r"<(script|style|nav|header|footer|aside)\b.*?</\1>", " ", page, flags=re.S | re.I)
    paragraphs = (strip_html(p) for p in re.findall(r"<p[\s>].*?</p>", page, re.S | re.I))
    return " ".join(p for p in paragraphs if len(p) > 60 and not BOILERPLATE.search(p))[:600]


def _allowed(url):
    """Whether the site's robots.txt lets this program read the page. A site with no robots.txt allows it."""
    host = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    if host not in _robots:
        rules = RobotFileParser()
        try:
            rules.parse(get(host + "/robots.txt", tries=1, timeout=20).decode("utf-8", "replace").splitlines())
        except Exception as e:
            if getattr(e, "code", None) not in (404, 410):
                return False  # not known: ask again at the next pull
            rules.parse([])
        _robots[host] = rules
    return _robots[host].can_fetch(UA["User-Agent"], url)


def wants_article(r):
    """A stored-to-be headline whose place its article could give, or give closer: an outlet's own story placed by a
    town's or a province's centre, or one that names no place, of someone hurt, held or driven out. Not national
    politics, which happens nowhere in particular."""
    return (r["source"].startswith("rss-") and (r["url"] or "").startswith("http") and not CAPITAL_STORY.search(r["title"])
            and (bool(HARM.search(r["title"])) if r["located"] == "country"
                 else len(r["detail"] or "") < 400  # a longer summary is the article's opening already
                 and "," not in (r["place"] or "") and r["place"] not in SPOTS))


def read_leads(urls):
    """{url: lead} for the pages that could be read; '' for one that is gone or has no text, so it is not asked again. A
    page that failed for now is left out. One request at a time per site."""
    by_site = {}
    for url in urls:
        by_site.setdefault(urlsplit(url).netloc, []).append(url)

    def site(pages):
        out = {}
        for i, url in enumerate(pages):
            try:
                if i:
                    time.sleep(1)
                out[url] = article_lead(get(url, tries=1, timeout=30).decode("utf-8", "replace")) if _allowed(url) else None
            except Exception as e:
                code = getattr(e, "code", None)
                print(f"articles: {url}: {type(e).__name__}: {e}", file=sys.stderr)
                if code in (403, 429):  # the site refuses: leave it alone until the next pull
                    break
                out[url] = "" if code in (404, 410) else None
        return out
    with ThreadPoolExecutor(8) as pool:
        return {u: lead for out in pool.map(site, by_site.values()) for u, lead in out.items() if lead is not None}


def placed_by_article(r, lead):
    """The row with its article's first lines as its text, when they name where it happened; else the row as it was.
    The lines must be about the headline: some pages open with other stories' teasers."""
    about = set(re.findall(r"\w{4,}", r["title"].lower()))
    if re.search(r"Sandiganbayan|Senate|Supreme Court|Court of Appeals|Department of", (lead or "")[:250]):
        return r  # a national office's announcement: the towns in it are examples
    filed = lead and len(about & set(re.findall(r"\w{4,}", lead.lower()))) >= 2 and file_headline(r["source"], r["actors"], r["url"], r["title"], lead)
    if not filed or filed[1][2] == "country":
        return r
    # a report that has a place moves only to a closer one inside it: a town of its province, a barangay of its town
    if r["located"] == "area" and (filed[1][2] != "name" or filed[1][3] == r["place"]) or r["located"] == "name" and (
            "," not in filed[1][3]):
        return r
    cat, loc = filed
    return {**r, "category": cat, "lat": loc[0], "lng": loc[1], "located": loc[2], "place": loc[3], "detail": lead}
