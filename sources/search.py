"""Web search as a single ingestion adapter: one module, one credential (Bing API key),
one rate limit. Reuses locate(), word_category(), dedup(), upsert() from the existing
pipeline. Search engines already index Twitter, Facebook, Reddit, and news sites, so
this replaces per-platform modules with one adapter.

Stdlib only: urllib, json, html.parser, re, collections.
"""
import json
import re
import time
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urlencode

from .common import get, strip_html, iso, ts
from .keywords import SOCIAL_WORDS, word_category
from .news import parse_feed
from .places import locate


# ---- Semantic similarity (stdlib only: bag-of-words cosine) ----
# Replaces exact substring matching in SOCIAL_WORDS with cosine similarity on
# tokenised text. Catches paraphrases: "quake" ~ "tremor" ~ "ground shook".

_STOP = {"the", "a", "an", "is", "are", "was", "were", "in", "on", "at", "to",
         "of", "and", "or", "for", "with", "by", "from", "as", "it", "this",
         "that", "be", "has", "have", "had", "not", "but", "so", "if", "then"}


def _tokens(text):
    return [w for w in re.findall(r"\w+", (text or "").lower()) if len(w) > 2 and w not in _STOP]


def cosine_similarity(a, b):
    """Cosine similarity between two texts (0.0..1.0)."""
    va, vb = Counter(_tokens(a)), Counter(_tokens(b))
    if not va or not vb:
        return 0.0
    dot = sum(va[w] * vb[w] for w in va if w in vb)
    na = sum(v * v for v in va.values()) ** 0.5
    nb = sum(v * v for v in vb.values()) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


# Category descriptions for semantic matching (topic -> representative text)
_CATEGORY_DESC = {
    "disaster.earthquake": "earthquake quake tremor seismic magnitude richter fault tectonic",
    "disaster.wildfire": "wildfire forest fire bushfire blaze burning",
    "disaster.storm": "storm typhoon hurricane cyclone tornado thunderstorm",
    "disaster.flood": "flood flooding inundation water level rise",
    "disaster.volcano": "volcano eruption lava ash magma",
    "conflict.armed": "armed clash battle fighting combat war attack",
    "conflict.mass_violence": "mass violence massacre shooting rampage",
    "unrest.protest": "protest demonstration rally march strike",
    "unrest.riot": "riot mob violence vandalism",
    "crime.homicide": "homicide murder killing death",
    "crime.violent": "assault violence attack stabbing",
    "health.disease": "disease outbreak epidemic virus infection",
    "politics.election": "election vote ballot campaign",
    "mobility.traffic": "traffic road closure congestion",
    "mobility.crash": "crash accident collision",
    "news.other": "news headline report",
}


def semantic_category(text):
    """Return the best-matching category id by cosine similarity, or None."""
    best, score = None, 0.25  # threshold: below this, no match
    for cat, desc in _CATEGORY_DESC.items():
        s = cosine_similarity(text, desc)
        if s > score:
            best, score = cat, s
    return best


# ---- HTML article scraper (stdlib html.parser) ----

class _TextExtractor(HTMLParser):
    """Extract visible text from an HTML page, skipping script/style/nav."""

    def __init__(self):
        super().__init__()
        self._skip = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "header", "footer", "aside"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "header", "footer", "aside") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)

    def text(self):
        return " ".join(" ".join(self.parts).split())


def scrape_article(url, tries=2):
    """Fetch a URL and extract its title and body text. Returns (title, body) or None."""
    try:
        html = get(url, tries=tries).decode("utf-8", "replace")
    except Exception:
        return None
    # title
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    title = strip_html(m.group(1)) if m else ""
    # body
    ext = _TextExtractor()
    try:
        ext.feed(html)
    except Exception:
        pass
    body = ext.text()
    # trim to reasonable length
    if len(body) > 2000:
        body = body[:2000]
    return title, body


# ---- Bing News Search API ----

def fetch_bing_news(query, api_key, count=20):
    """Query Bing News Search. Returns list of {title, url, snippet, date}."""
    if not api_key:
        return []
    params = {"q": query, "count": count, "mkt": "en-US", "safeSearch": "Moderate"}
    url = f"https://api.bing.microsoft.com/v7.0/news/search?{urlencode(params)}"
    try:
        data = json.loads(get(url, tries=2, headers={"Ocp-Apim-Subscription-Key": api_key}))
    except Exception:
        return []
    results = []
    for item in data.get("value", []):
        results.append({
            "title": item.get("name", ""),
            "url": item.get("url", ""),
            "snippet": item.get("description", ""),
            "date": item.get("datePublished", ""),
        })
    return results


# ---- Google News RSS (already in news.py, re-exposed here for search adapter) ----

def fetch_google_news_search(query):
    """Google News RSS search. Returns list of {title, url, snippet, date}."""
    url = f"https://news.google.com/rss/search?q={urlencode({'q': query})}&hl=en-US&gl=US&ceid=US:en"
    try:
        xml = get(url, tries=2)
    except Exception:
        return []
    results = []
    for title, link, when, summary in parse_feed(xml):
        results.append({"title": title, "url": link, "snippet": summary, "date": when})
    return results


# ---- Unified search adapter ----

def search_row(result, source="search"):
    """Build an event dict from a search result, reusing locate() and semantic_category()."""
    text = f"{result.get('title', '')} {result.get('snippet', '')}"
    cat = semantic_category(text) or word_category(text)
    if not cat:
        return None
    loc = locate(text)
    if not loc:
        return None
    when = result.get("date") or ""
    if not when:
        from datetime import datetime, timezone
        when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    # normalise date string
    try:
        # Bing returns ISO 8601
        dt = when.replace("Z", "+00:00")
        from datetime import datetime as dt_cls
        parsed = dt_cls.fromisoformat(dt)
        when = parsed.strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError):
        pass
    return {
        "source": source,
        "source_id": result.get("url", text[:80]),
        "category": cat,
        "event_time": when,
        "time_kind": "reported",
        "lat": loc[0],
        "lng": loc[1],
        "located": loc[2],
        "place": loc[3],
        "title": (result.get("title") or "")[:200],
        "detail": (result.get("snippet") or "")[:500],
        "url": result.get("url"),
    }


def fetch_search(queries, bing_key=None, scrape_bodies=False):
    """Unified search adapter: queries Bing + Google News, returns deduped event rows."""
    rows = []
    for q in (queries or []):
        q = q.strip()
        if not q:
            continue
        # Bing News
        for r in fetch_bing_news(q, bing_key):
            row = search_row(r, source="bing-news")
            if row:
                rows.append(row)
        # Google News RSS
        for r in fetch_google_news_search(q):
            row = search_row(r, source="google-news-search")
            if row:
                rows.append(row)
        time.sleep(0.5)  # rate limit between queries
    # Optional: scrape article bodies for richer text
    if scrape_bodies:
        enriched = []
        for row in rows:
            if row.get("url"):
                scraped = scrape_article(row["url"])
                if scraped:
                    title, body = scraped
                    if body and len(body) > len(row.get("detail", "")):
                        row["detail"] = body[:500]
                        # re-categorize with richer text
                        cat = semantic_category(f"{row['title']} {body}")
                        if cat:
                            row["category"] = cat
            enriched.append(row)
        rows = enriched
    # dedup by url
    seen = set()
    out = []
    for r in rows:
        key = r.get("url") or r["source_id"]
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out
