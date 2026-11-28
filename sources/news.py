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


# Outlet feeds read directly. Each stands alone: a dead URL is logged, the rest still load. Add any RSS/Atom feed here.
NEWS_FEEDS = {
    "bbc": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "aljazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "guardian": "https://www.theguardian.com/world/rss",
    "nyt": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
    "npr": "https://feeds.npr.org/1004/rss.xml",
    "dw": "https://rss.dw.com/rdf/rss-en-all",
    "france24": "https://www.france24.com/en/rss",
    "un-news": "https://news.un.org/feed/subscribe/en/news/all/rss.xml",
    "abc-au": "https://www.abc.net.au/news/feed/51120/rss.xml",
    "cbc": "https://www.cbc.ca/webfeed/rss/rss-world",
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


def parse_news(xml, source):
    for title, link, when, summary in parse_feed(xml):
        title = " ".join(title.split())
        kind = word_kind(f"{title} {summary}", NEWS_WORDS)
        loc = kind and locate(f"{title}. {summary}")
        if not loc:
            continue
        outlet = None
        if source == "google-news" and " - " in title:  # Google titles end in " - Outlet"
            title, outlet = title.rsplit(" - ", 1)
        # Google lists one story per edition under different links, so its id is the headline plus outlet
        yield {"source": source, "source_id": f"{title}|{outlet}".lower() if source == "google-news" else link or title,
               "category": f"headline.{kind}", "event_time": when, "time_kind": "published",
               "lat": loc[0], "lng": loc[1], "located": loc[2], "place": loc[3], "title": title[:200],
               "detail": summary[:600] if summary and summary != title and source != "google-news" else None,
               "actors": outlet or source.removeprefix("rss-").replace("-", " ").title(), "url": link}


def fetch_google_news(when, editions=GNEWS_EDITIONS):
    """when: a Google date operator, 'when:7d' or 'after:2005-01-01 before:2005-02-01'."""
    urls = []
    for kind in ("disaster", "unrest", "crime"):
        q = " OR ".join(w for w, k in NEWS_WORDS.items() if k == kind) + " " + when
        urls += [f"https://news.google.com/rss/search?{urlencode({'q': q, 'hl': 'en-' + ed, 'gl': ed, 'ceid': ed + ':en'})}"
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
    rows = []
    for name, url in NEWS_FEEDS.items():
        try:  # one dead feed must not drop the others
            rows += parse_news(get(url, tries=1), f"rss-{name}")
        except Exception as e:
            print(f"news-feeds: {name} failed, {type(e).__name__}: {e}", file=sys.stderr)
    return dedup(rows)
