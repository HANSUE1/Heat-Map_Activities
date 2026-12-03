# Social Media Monitoring — Technical Implementation Plan

## 1. Scope and constraints

The project is **stdlib-only Python** (no pip dependencies). Any new integration
must therefore use `urllib`, `json`, `html.parser`, `re`, `xml.etree` only, or
shell out to a vendored binary. The existing pipeline is:

```
fetch_<source>()  →  parse_<source>()  →  social_row() / event dict  →  dedup()  →  upsert()
```

`social_row` in `sources/social.py` already enforces: retrospective filtering,
magnitude filtering, location via `sources/places.py`, and category via
`sources/keywords.py`. The new feature must reuse these, not duplicate them.

## 2. What already exists (do not rebuild)

`sources/social.py` already pulls:
- Mastodon (tag timelines, 3 instances)
- Bluesky (public AppView search + authed fallback)
- Reddit (OAuth app-only search)
- Telegram (public channel web preview)
- Facebook/Instagram (RSS/Atom bridge feeds)
- Instagram Graph API (business discovery)

`sources/news.py` pulls Google News RSS and 100+ outlet feeds.
`sources/gdelt.py` pulls GDELT 2.0 events.

**Gap the new feature fills:** real-time automated web search for breaking news
that has not yet appeared in any RSS feed or GDELT export, plus scraping of
platforms without a public API (X, TikTok, Facebook search, Instagram search).

## 3. Architecture: new module `sources/search.py`

```
sources/search.py
├── fetch_search(query, provider)        # web search API call
├── parse_search_results(html/json)      # extract title, url, snippet, date
├── scrape_article(url)                 # fetch + extract body text
├── fetch_social_platform(platform)      # platform-specific scraping
├── parse_social_post(html)             # extract post text, author, time
└── search_row(...)                     # builds event dict, reuses locate()/word_category()
```

Registered in `ingest.py` JOB list and `collector.py` live pull schedule.

## 4. APIs

| Provider | Type | Auth | Free tier | Use case |
|---|---|---|---|---|
| Google News RSS | RSS | None | Unlimited | Headline discovery (already in `news.py`) |
| Bing News Search | REST | API key | 1k/month | Structured news search with date filter |
| NewsAPI.org | REST | API key | 100/day (dev) | Article metadata + full text |
| SerpAPI | REST | API key | 100/month | Google/Bing results scraping-as-a-service |
| Brave Search API | REST | API key | 2k/month | Privacy-focused search |
| GNews.io | REST | API key | 100/day | Google News structured API |

**Recommended:** Bing News + NewsAPI as primary (structured JSON, date filters,
language filter). SerpAPI as fallback for platforms without an API.

All calls go through `sources/common.py:get()` (retries, TLS via certifi).

## 5. Web scraping methodologies

### 5.1 Static HTML scraping (stdlib `html.parser`)

For pages without an API (Facebook public pages, Instagram public profiles, X
tweets via nitter mirrors):

```python
class LinkExtractor(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag == "a": self.links.append(dict(attrs))
    def handle_data(self, data):
        self.text.append(data)
```

Reuse `strip_html()` from `common.py`. Parse with regex only as last resort
(Telegram preview already does this — see `parse_telegram`).

### 5.2 JavaScript-rendered pages

stdlib cannot execute JS. Options:
- **Playwright/Selenium** — violates stdlib-only constraint; recommend as an
  optional extra (`pip install playwright`) invoked via subprocess.
- **RSS/Atom bridges** — preferred; already used for Facebook/Instagram.
- **Third-party scraping APIs** — SerpAPI, ScrapingBee (paid).

### 5.3 Rate limiting and politeness

- `time.sleep()` between requests (already implicit in `get()` retries).
- Respect `robots.txt` — parse with `urllib.robotparser`.
- User-Agent rotation via `common.py` headers.
- Per-domain request caps stored in a `rate_limits` dict.

## 6. Data collection workflows

### 6.1 Real-time search workflow (live, every 5 min)

```
1. Load SEARCH_QUERIES from env (comma-separated keywords)
2. For each provider (Bing, NewsAPI, SerpAPI):
   a. GET search results for each query
   b. Parse JSON → list of {title, url, snippet, published_at}
   c. For each result:
      - scrape_article(url) → extract body text (if full text needed)
      - cat = word_category(title + " " + snippet)
      - loc = locate(title + " " + snippet)  # from places.py
      - if loc: build event dict, append to rows
3. dedup(rows)  # merge identical stories
4. upsert(con, rows)
```

### 6.2 Social platform scraping workflow

```
1. For each platform in SOCIAL_PLATFORMS env:
   a. Fetch public page/profile (HTML or API)
   b. Extract posts (text, author, timestamp, url)
   c. For each post:
      - cat = word_category(text)
      - if cat and not retrospective: loc = locate(text)
      - if loc: build social_row(...)
2. dedup(rows)
3. upsert(con, rows)
```

### 6.3 Historical backfill workflow

```
1. python ingest.py --since YYYY-MM-DD --search
2. For each month from since to now:
   a. Query search APIs with date range filter
   b. Paginate through results
   c. Process as in 6.1
   d. Mark month as covered in coverage table
```

## 7. Integration points

### 7.1 `ingest.py` JOB list

Add entries:
```python
"search": lambda s, e, mag: fetch_search(env("SEARCH_QUERIES").split(","), s, e),
"twitter": lambda s, e, mag: fetch_twitter(env("TWITTER_BEARER_TOKEN"), s, e),
```

### 7.2 `collector.py` live pull

Add to `LIVE_SOURCES` dict with appropriate interval (search: 5 min, social: 5 min).

### 7.3 `store.py` categories

No new categories needed — reuse existing `CATEGORIES` (disaster, conflict, unrest,
crime, health, politics, mobility, news). `word_category()` in `keywords.py`
already maps search words to categories.

### 7.4 `server.py` /api/status

Add source entries for `search`, `twitter`, etc. so the Sources tab shows
pull status.

## 8. Environment variables (add to `.env.example`)

```
# Web search
SEARCH_QUERIES=earthquake Philippines,typhoon,protest Manila
BING_API_KEY=
NEWSAPI_KEY=
SERPAPI_KEY=

# Twitter/X (paid API)
TWITTER_BEARER_TOKEN=

# TikTok (no public API; use third-party scraper)
TIKTOK_SCRAPER_URL=

# Rate limiting
SEARCH_RATE_LIMIT_PER_MIN=30
```

## 9. Anti-bot and ToS considerations

- **Facebook/Instagram search:** No public API. Use RSS bridges (already
  supported) or Meta's Content Library (researcher access only).
- **X/Twitter:** Paid API ($100/month basic). Free tier removed in 2023.
- **TikTok:** No public search API. Third-party scrapers exist but violate ToS.
- **Reddit:** Already supported via OAuth (free, rate-limited).
- **Google:** No official search API (Custom Search is paid, limited). Use
  Google News RSS (free) or SerpAPI.

**Recommendation:** Prioritize Bing News + NewsAPI + Google News RSS (all
legitimate, structured APIs). Use scraping only for platforms already
supported via RSS bridges. Do not build scrapers for X/TikTok/Facebook search
without legal review — recommend SerpAPI as the compliant intermediary.

## 10. Implementation order

1. **Phase 1 (1-2 days):** `sources/search.py` with Bing News + NewsAPI
   integration. Reuse `locate()`, `word_category()`, `dedup()`, `upsert()`.
2. **Phase 2 (1 day):** Register in `ingest.py` and `collector.py`. Add
   env vars to `.env.example`. Add sources to `/api/status`.
3. **Phase 3 (2-3 days):** Article body scraping via `html.parser`. Add
   `scrape_article()` with readability-style extraction (title, body, date).
4. **Phase 4 (optional):** Playwright subprocess for JS-rendered pages.
   Separate optional dependency, not in stdlib path.
5. **Phase 5 (optional):** Twitter/X integration via paid API. Gate behind
   `TWITTER_BEARER_TOKEN` env var.

## 11. Testing strategy

- Unit tests in `test_heatmap.py` for `parse_search_results()`,
  `scrape_article()`, `search_row()`.
- Mock HTTP responses using `unittest.mock.patch` on `sources.common.get`.
- Integration test: run `python ingest.py --since <yesterday> --search` and
  verify events appear in `events.db`.
- Rate limit test: verify `time.sleep` is called between requests.

## 12. Files to create/modify

| File | Action | Description |
|---|---|---|
| `sources/search.py` | Create | Web search + article scraping module |
| `sources/common.py` | Modify | Add `scrape_html()`, `parse_robots()` helpers |
| `ingest.py` | Modify | Add `search` and `twitter` jobs |
| `collector.py` | Modify | Add search to live pull schedule |
| `server.py` | Modify | Add search sources to `/api/status` |
| `.env.example` | Modify | Add search API keys and queries |
| `test_heatmap.py` | Modify | Add tests for new parsers |

## 13. Estimated effort

- Phase 1-2: 2-3 days (core search integration)
- Phase 3: 2-3 days (article scraping)
- Phase 4-5: 3-5 days (optional, platform-specific)
- Total: 4-6 days for core, 7-11 days with optional phases
