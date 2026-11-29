"""News headlines: Google News RSS search and outlet RSS/Atom feeds, placed by the city they name."""
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

from .common import dedup, get, strip_html, ts
from .keywords import NEWS_WORDS, word_kind
from .places import locate

# Google News search aggregates thousands of outlets. One query per kind and edition, ~100 newest items each.
# shortcut: English editions only, since the search words and the city matching are English; add editions as needed.
GNEWS_EDITIONS = ("US", "GB", "IN", "AU", "CA", "PH", "NG", "ZA", "KE", "SG")


# Outlet feeds read directly: key (stored as source "rss-<key>") -> (outlet name, URL).
# Each stands alone: a dead URL is logged, the rest still load. Add any RSS/Atom feed here.
NEWS_FEEDS = {
    # world desks
    "bbc": ("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    "aljazeera": ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    "guardian": ("The Guardian", "https://www.theguardian.com/world/rss"),
    "nyt": ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml"),
    "npr": ("NPR", "https://feeds.npr.org/1004/rss.xml"),
    "dw": ("DW", "https://rss.dw.com/rdf/rss-en-all"),
    "france24": ("France 24", "https://www.france24.com/en/rss"),
    "un-news": ("UN News", "https://news.un.org/feed/subscribe/en/news/all/rss.xml"),
    "abc-au": ("ABC Australia", "https://www.abc.net.au/news/feed/51120/rss.xml"),
    "cbc": ("CBC", "https://www.cbc.ca/webfeed/rss/rss-world"),
    "sky": ("Sky News", "https://feeds.skynews.com/feeds/rss/world.xml"),
    "euronews": ("Euronews", "https://www.euronews.com/rss?level=theme&name=news"),
    "irishtimes": ("Irish Times", "https://www.irishtimes.com/arc/outboundfeeds/feed-world/?outputType=xml"),
    "elpais-en": ("El País", "https://feeds.elpais.com/mrss-s/pages/ep/site/english.elpais.com/portada"),
    "meduza": ("Meduza", "https://meduza.io/rss/en/all"),
    "globalvoices": ("Global Voices", "https://globalvoices.org/feed/"),
    # United States
    "cbs": ("CBS News", "https://www.cbsnews.com/latest/rss/world"),
    "abc-us": ("ABC News", "https://abcnews.go.com/abcnews/internationalheadlines"),
    "nbc": ("NBC News", "https://feeds.nbcnews.com/nbcnews/public/world"),
    "fox": ("Fox News", "https://moxie.foxnews.com/google-publisher/world.xml"),
    "washpost": ("Washington Post", "https://feeds.washingtonpost.com/rss/world"),
    "latimes": ("LA Times", "https://www.latimes.com/world-nation/rss2.0.xml"),
    # Asia and the Pacific
    "toi": ("Times of India", "https://timesofindia.indiatimes.com/rssfeeds/296589292.cms"),
    "hindu": ("The Hindu", "https://www.thehindu.com/news/international/feeder/default.rss"),
    "ndtv": ("NDTV", "https://feeds.feedburner.com/ndtvnews-world-news"),
    "dawn": ("Dawn", "https://www.dawn.com/feeds/home"),
    "scmp": ("South China Morning Post", "https://www.scmp.com/rss/91/feed"),
    "japantimes": ("Japan Times", "https://www.japantimes.co.jp/feed/"),
    "yonhap": ("Yonhap", "https://en.yna.co.kr/RSS/news.xml"),
    "cna": ("CNA", "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml"),
    "straitstimes": ("Straits Times", "https://www.straitstimes.com/news/world/rss.xml"),
    "bangkokpost": ("Bangkok Post", "https://www.bangkokpost.com/rss/data/topstories.xml"),
    "rappler": ("Rappler", "https://www.rappler.com/feed/"),
    "inquirer": ("Inquirer", "https://newsinfo.inquirer.net/feed"),
    "gma": ("GMA News", "https://data.gmanetwork.com/gno/rss/news/feed.xml"),
    "philstar": ("Philstar", "https://www.philstar.com/rss/headlines"),
    # Europe's east and the Middle East
    "kyivindependent": ("Kyiv Independent", "https://kyivindependent.com/news-archive/rss/"),
    "timesofisrael": ("Times of Israel", "https://www.timesofisrael.com/feed/"),
    # Africa
    "africanews": ("Africanews", "https://www.africanews.com/feed/rss"),
    "allafrica": ("AllAfrica", "https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf"),
    "premiumtimes": ("Premium Times", "https://www.premiumtimesng.com/feed"),
    # Latin America
    "mercopress": ("MercoPress", "https://en.mercopress.com/rss/"),
    "batimes": ("Buenos Aires Times", "https://www.batimes.com.ar/feed"),
    # humanitarian reports: ReliefWeb's disaster pages (its general updates name only a country, so none can be placed)
    "reliefweb-disasters": ("ReliefWeb", "https://reliefweb.int/disasters/rss.xml"),
}


def parse_feed(xml):
    """RSS 2.0, RSS 1.0 (RDF) or Atom -> (title, link, utc time, summary). Namespaces are ignored."""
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
            t = parsedate_to_datetime(when) if when[:1].isalpha() else datetime.fromisoformat(when.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        yield text(el, "title"), text(el, "link", "guid"), ts(t), strip_html(text(el, "description", "summary"))


def parse_news(xml, source, outlet_name=None):
    for title, link, when, summary in parse_feed(xml):
        title = " ".join(title.split())
        outlet = None
        if source == "google-news":
            if " - " in title:  # Google titles end in " - Outlet"
                title, outlet = title.rsplit(" - ", 1)
            summary = ""  # Google's description is the headline plus the outlet: "The Manila Times" would place it in Manila
        kind = word_kind(f"{title} {summary}", NEWS_WORDS) or "other"  # every headline is kept; only unplaceable ones drop
        loc = locate(f"{title}. {summary}")
        if not loc:
            continue
        # Google lists one story per edition under different links, so its id is the headline plus outlet
        yield {"source": source, "source_id": f"{title}|{outlet}".lower() if source == "google-news" else link or title,
               "category": f"headline.{kind}", "event_time": when, "time_kind": "published",
               "lat": loc[0], "lng": loc[1], "located": loc[2], "place": loc[3], "title": title[:200],
               "detail": summary[:600] if summary and summary != title else None,
               "actors": outlet or outlet_name or source.removeprefix("rss-").replace("-", " ").title(), "url": link}


def fetch_google_news(when, editions=GNEWS_EDITIONS, top=False):
    """when: a Google date operator, 'when:7d' or 'after:2005-01-01 before:2005-02-01'.
    top: also read each edition's top stories, world and national sections (all news, live only: they have no dates)."""
    urls = []
    for kind in ("disaster", "unrest", "crime"):
        q = " OR ".join(w for w, k in NEWS_WORDS.items() if k == kind) + " " + when
        urls += [f"https://news.google.com/rss/search?{urlencode({'q': q, 'hl': 'en-' + ed, 'gl': ed, 'ceid': ed + ':en'})}"
                 for ed in editions]
    if top:
        for path in ("rss", "rss/headlines/section/topic/WORLD", "rss/headlines/section/topic/NATION"):
            urls += [f"https://news.google.com/{path}?{urlencode({'hl': 'en-' + ed, 'gl': ed, 'ceid': ed + ':en'})}"
                     for ed in editions]
    def page(url):  # one throttled or failed edition must not drop the other 29 queries
        try:
            return get(url)
        except Exception as e:
            print(f"google-news: {type(e).__name__}: {e}", file=sys.stderr)
            return None
    with ThreadPoolExecutor(4) as pool:
        pages = [p for p in pool.map(page, urls) if p]
    if not pages:
        raise RuntimeError("every Google News query failed")
    return dedup(r for p in pages for r in parse_news(p, "google-news"))


def fetch_news_feeds():
    def feed(item):
        name, (outlet, url) = item
        try:  # one dead feed must not drop the others
            return list(parse_news(get(url, tries=1), f"rss-{name}", outlet))
        except Exception as e:
            print(f"news-feeds: {name} failed, {type(e).__name__}: {e}", file=sys.stderr)
            return []
    with ThreadPoolExecutor(8) as pool:  # 44 feeds one by one would hold the 5-minute pull for ages if a few stall
        return dedup(r for rows in pool.map(feed, NEWS_FEEDS.items()) for r in rows)
