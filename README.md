# Event Heat Map, Philippines

A live heat map of what is happening in the Philippines and its waters: earthquakes, typhoons, floods, fires, volcanoes,
official warnings, protests, conflict and crime, from agencies, Philippine news and public social posts. Filter by date
range, by what happened (topic) and by how we know (evidence). It needs only Python 3.10+ and no packages; if `certifi`
is installed, it is used for TLS.

```
python server.py     # open http://localhost:8000
```

- `/` is the landing page: how the last 24 hours' reports were placed (exact point, town, province,
  no place named), the newest reports in a row, and a log of the day's placed reports numbered against a chart of the
  islands (pointing at one lights its place), with national news that names no place in its own column.
- `/map.html` is the map, framed on the Philippines with its border outlined. The search box (`/`) keeps only the reports
  whose title, text or place holds every word, on the map, in the lists and in the counts. The address holds the filters
  and the view, so a reload or a copied link opens the same map. The Status tab has the
  status of the country: the last 24 hours' report activity against the daily average of the six full days before today, reports per day and per topic, and how many
  crime and police reports came in the last 24 hours, 7 days, 30 days and year. Pointing
  at a report lights its place on the map.

The area kept is set in `region.py`: Philippine land, plus the sea inside PAGASA's Philippine Area of Responsibility
(PAR) and Tawi-Tawi's islands just south of it, without other countries' land (southern Taiwan and northern Sabah fall
inside PAR). Every pull drops reports outside it, and so does the re-placing at each server start.

The server answers only requests addressed to `localhost`, `127.0.0.1` or `[::1]` and refuses cross-site requests, so
another web page open in the browser cannot read the API or queue history downloads.

## Collection

- **Live:** on start the server catches up from the newest stored event (an empty database gets the last 30 days of
  hazards and 7 days of news), then pulls each feed on its own schedule: earthquakes every 2 minutes, most feeds every
  5, slow ones (FIRMS, GDACS, GVP, UCDP, ACLED) less often. The map reloads its view every 60 seconds and pauses while a popup is open.
  The chip in the top bar says so: Live, Paused, Not live (`--no-collect`) or Offline (the server does not answer).
- **History:** pick a range older than 30 days and the server fetches those months (USGS earthquakes, NASA EONET events,
  Google News headlines), newest month first, once each. A month with a failed download keeps what arrived and is tried again.
- **Sources** (the pill in the top bar; its dot turns red when a feed fails): every feed, how many events its last pull
  stored, its median delay from event to map, and its error if it failed, classified (`missing_config` when its
  credentials are not set, else `auth`, `rate_limit`, `not_found`, `server`, `network` or `parse` — what to fix next).

### Captured feeds (X, Instagram, Facebook)

These sites have no free post search, so a browser can scroll their search pages for you and the map keeps the posts
their pages load. It needs Playwright (`pip install -r requirements-playwright.txt`, then
`python -m playwright install chromium`). Set these in `.env`:

| Setting | Meaning |
|---|---|
| `CAPTURE_URLS` | Comma-separated pages to scroll, e.g. `https://x.com/search?q=baha%20(Manila%20OR%20Cebu)&f=live,https://x.com/search?q=sunog%20(Manila%20OR%20Cebu)&f=live`. Off when unset. Write a comma inside a URL as `%2C` |
| `CAPTURE_CDP_URL` | Optional. Use your own running Chrome instead of the server's headless one, e.g. `http://localhost:9222` |
| `CAPTURE_INTERVAL_MINUTES` | Minutes between runs (default 15). `0` turns captures off |

Name places in the searches: a post that names no Philippine place is dropped, and so is an earthquake post that only
relays a magnitude. A home feed (`https://x.com`) rarely has posts the map keeps. Facebook search needs a login.

Each run opens every URL, scrolls it up to 5 times, stores the posts that use a search word and name a Philippine
place (like the other social feeds), then deletes the captured files. A failed run is logged and shown on the Sources
tab as `captures`, and the server keeps running. While no Chrome is open at `CAPTURE_CDP_URL`, runs are skipped and the
tab does not list `captures`; the next run after you open it picks up again.

Social capture: authors are not stored and only a 200-character title is kept.
Some captures use an authenticated session (saved Playwright profile or your own
Chrome via CDP) — X and Facebook return 403/404 when logged out. Post URLs and
ids from X, Mastodon and Bluesky hold no author handle; those of the listed Telegram
channels and Facebook pages may hold the page's name, the only link such a post has. A
link still opens the author's post, Bluesky links and ids hold the account's
permanent id (DID), and post text may @mention people. Do not treat these rows as
anonymous.

Without `CAPTURE_CDP_URL`, the run uses the profile in `.playwright-profile/`, headless. Log in to each site there once
with `python examples/capture_json.py https://x.com --match graphql --login`. Some sites serve less to a headless
browser; if posts stop coming, use `CAPTURE_CDP_URL` with Chrome started as
`chrome --remote-debugging-port=9222 --user-data-dir=C:\chrome-debug` (log in to the sites in that window once). While
that port is open, any program on this machine can control that Chrome: start it only on a machine you trust.
`python ingest.py --captures raw_capture` stores the posts in files you captured by hand with `examples/capture_json.py`.

`python server.py --no-collect` serves the map without collecting (and without captures). `ingest.py` runs one-off pulls and heavy history:

```
python ingest.py --since 2013-04-01 --history gdelt   # GDELT news events, ~10 MB download per day
```

## Dates and what each report holds

Times show in your browser's time zone (Philippine Time for most users), and the date range means your local days.
Each report says what its time is:

| Shown as | Meaning | Sources |
|---|---|---|
| Happened | when the event took place | USGS, EMSC, GDACS, UCDP, ACLED |
| Last observed / Detected | when a satellite or agency last saw it | EONET, FIRMS |
| Issued | when a warning was published | IFRC Alert Hub |
| Reported / Published / Posted | when an article or post appeared | GDELT, Google News, outlet feeds, social posts |

Sources that only know the day (UCDP, ACLED, GDELT history, EONET and GDACS wildfires and floods, Philstar's papers, Google
News' older stories) or the week (GVP) show the date with "time not given". The landing page's log, which goes by the
hour, leaves those out. Each report also carries, when the source has it: place, severity, deaths, who was involved, the
source's own description, and how it was placed: the source's exact point, the centre of an area, or the centre of a
town, district or barangay named in the text (approximate).

Every report links to its source. A post without a link is not stored. A post by just anyone (Mastodon, Bluesky, X) is
stored but shown only once a news outlet, an agency or a listed page reports the same kind of event within about 25 km
and two days (`BACKED` in `store.py`). UCDP names the article it read but gives no link to it, so its link is a search
for that article.

## Topics and evidence

- **What happened:** Natural hazards (earthquake, wildfire, fire hotspot, storm, flood, volcano, drought, other),
  Conflict & security (armed clashes, mass violence, bombing), Civil unrest (protest, riot), Crime & policing (homicide,
  assault, sexual assault, kidnapping, robbery, arrest,
  illegal drugs, corruption), Public health (disease, outbreak), Elections (vote-buying, election trouble), Traffic & mobility (traffic and road closures, road crashes, transport strikes) and
  Other serious news (deaths and accidents of no one kind). The last three come only from headlines and posts.
- **Bad news only:** a headline gets on the map when it reports a crime, an accident, a hazard, unrest, an outbreak or
  wrongdoing in office (`news_category` in `sources/keywords.py`). Sport, showbiz, lifestyle, business, good news (aid,
  awards, drills, launches) and the government's ordinary work are dropped, and so are columns, world news and anything
  the outlet files under such a section (`file_headline` in `sources/news.py`). The same rules clean the stored reports at
  each start, which deletes what they no longer let in. To let a kind of story in, add its word to `SERIOUS`; to keep one
  out, add it to `SOFT` (sport, showbiz), `GOOD` (good news) or `NOT_AN_EVENT` (a figure of speech, "fire drill").
- **How we know:** Official & measured (agencies, sensors, UCDP, ACLED), News headline (Google News and outlet feeds),
  Machine-coded news (GDELT), Social post. On the map each report
  is its topic's symbol (the rail shows the same ones) in a circle: filled official, ring headline, dashed ring coded,
  small thin ring post.

Headlines and posts take the topic of the word that found them (`NEWS_WORDS` in `sources/keywords.py`), in English,
Filipino and Cebuano (baha, lindol, linog, bagyo, sunog, trapik, pinatay, holdap, tigil-pasada...). Words match their
longer forms ("flood" finds "flooding") except those in `WHOLE_WORDS` ("baha" must not find "bahay") and the endings in
`NOT_ENDING` ("protest" must not find "Protestant"). The **View**
menu has four starting points; **Edit types** opens every type against the four evidence levels, with counts.

## Live traffic

With a free TomTom key the map draws how the roads move now: **heavy** (red, widest; under 35% of the road's free-flow
speed), **moderate** (amber; 35 to 75%), **light** (green, thin; 75% or more) and **closed** (dashed). The cuts are
TomTom's own. It is always the present, whatever dates are chosen. The map asks again every 2 minutes while its tab is
visible, and the switch under "Roads right now" turns the layer off.

1. Make a free account at https://developer.tomtom.com (no card) and copy its API key.
2. In `.env`, add `TOMTOM_API_KEY=` and the key. The key stays on the server; the page never gets it.
3. Restart `server.py`. It prints `traffic: live (TomTom)`, or why not; the Sources panel shows the same.

The free tier is 200,000 tiles a month; a desktop view is about 4 to 6 tiles. The country view shows main roads only,
city streets appear as you zoom in. Where the two directions of a road differ, the slower one shows.

## Sources

| Source | Types | Notes |
|---|---|---|
| USGS | earthquake | M2.5+ (`--min-mag`), asked only for the Philippine area |
| EMSC | earthquake | Quakes USGS does not list; its copies of USGS solutions are dropped, also when USGS lists the quake later |
| NASA EONET | wildfire, storm, flood, volcano | Events taken from GDACS merge with the GDACS rows |
| GDACS | storm, flood, volcano, drought, wildfire | Static RSS feeds (ongoing and last 7 days) |
| NASA FIRMS | fire hotspot | MODIS detections for Southeast Asia, confidence 80+; includes farm burns |
| Smithsonian GVP | volcano | Weekly reports: Taal, Mayon, Kanlaon and others |
| IFRC Alert Hub | storm, flood, wildfire, other | Severe and Extreme CAP warnings from national agencies, PAGASA's among them |
| UCDP | armed clashes, mass violence | No account. Uppsala University's open files of deadly events, this year's, about a month late; checked for new ones once a day. CC BY 4.0: the map credits it. Kept when the town and the day are known |
| ACLED | armed clashes, mass violence, protest, riot | Optional free account (`ACLED_EMAIL`, `ACLED_PASSWORD`), Philippines only. Non-commercial use; the map credits ACLED as its terms ask |
| GDELT 2.0 | protest, riot, arrest, assault types, armed clashes, mass violence | Machine-coded from the news, English and translingual streams. Kept only when the headline in the article's link reports bad news and names a Philippine place, which also files and places it |
| Google News | any, by the word in the headline | Philippines edition: crisis searches limited to stories that mention the Philippines, plus top stories and national news. An outlet abroad must name the Philippines or a place in it. Google's redirect links are kept as they are: its robots.txt does not allow following them by program |
| Outlet feeds | same | National: Rappler, Inquirer (national and regions), GMA (national, nation and regions), ABS-CBN News, Philstar, Manila Times, Manila Bulletin, PTV News, BusinessWorld, Politiko, Interaksyon, Bombo Radyo, Brigada News, Journal News, and the tabloids Abante, Bandera, Bulgar, Pang-Masa and Banat (Cebuano), with the crime, metro and island sections of Inquirer, GMA and Rappler. Regional: The Freeman, SunStar and Cebu Daily News (Cebu), Panay News, Leyte Samar Daily Express, MindaNews, Edge Davao, Mindanao Times, Baguio Herald Express, Palawan News, Daily Guardian (Iloilo), Visayan Daily Star (Bacolod), Newsline and Davao Today (Davao), Punto! (Central Luzon), Bicol Mail, Politiko Bicol and eight Bombo Radyo stations. Also DSWD's DROMIC disaster reports (`NEWS_FEEDS` in `sources/news.py`). Inquirer's sites and Leyte Samar write Manila time labelled UTC; it is corrected |
| TomTom Traffic | live road speeds | Optional free key (`TOMTOM_API_KEY`). A map layer, not reports: nothing is stored or counted |
| Mastodon | any, by the word in the post | Public hashtag timelines; bot accounts skipped |
| Bluesky | same | Public post search, last hour; bot-labelled accounts and logged-out-hidden posts skipped |
| Telegram | bad news only, as headlines | Public channels' web previews (`t.me/s/...`), every 10 min |
| Facebook | same | The ~5 newest posts of some 50 news, police and disaster office pages, from Facebook's page widget, every 20 min |
| Instagram | same | The 6 newest posts of some 25 news outlets, from Instagram's profile embed, every 30 min |
| Reddit | bad news only, as headlines | Post titles of r/Philippines and some 25 local subreddits, as far as Google News lists them, every 30 min; they arrive some hours late. Reddit itself refuses programs without keys: it ended RSS and new API keys in late 2026. An existing app's keys (`REDDIT_CLIENT_ID`, `REDDIT_SECRET`) use its own search until March 2027 |
| Captured feeds: X, Instagram, Facebook | same | Optional pages a browser scrolls (`CAPTURE_URLS`, see [Captured feeds](#captured-feeds-x-instagram-facebook)) |
| Your searches | same | Optional Google News Philippines searches of your own, last day (`SEARCH_QUERIES`); stored as Google News headlines |

Telegram, Facebook, Instagram and Reddit are read logged out and need no setup; `.env.example` shows how to list your own pages.
Both Meta routes are undocumented and can stop at any time, and **Meta's terms do not allow automated collection without
its permission** (Instagram's robots.txt says so too). To turn one off, delete its line in `live_jobs` (`ingest.py`).
A page's posts must pass the same bad-news rule as headlines and name a place (`page_row` in `sources/social.py`).

Headlines and posts are placed by coordinates in the post, else by the biggest Philippine place named in the text, from
the GeoNames list of populated places of 1,000 or more people (`places-ph.txt`, built once from GeoNames' `PH.zip`,
about 2.5 MB). "Cebu City" also matches "Cebu", and names with "de" or "del" match whole ("Agusan del Sur", "Cagayan de
Oro"); a longer name's words are not read again ("Davao Oriental" is not Davao City). A town followed by its province
is the one in that province ("Pilar, Bohol", not the bigger Pilar in Bataan), or the province when the list has no such
town; a headline whose title names a province takes a town of that province from the text before its bureau's
dateline. Names that are also common words, surnames or countries Filipinos write
about (Jordan, Mexico) are skipped (`PLACE_STOP` in `sources/places.py`), unless their own province follows ("Luna,
Apayao"). Also skipped: a lawmaker's seat ("Batangas Rep. ..."), a newspaper's name ("told The Manila Times") and a
feed's "appeared first on Edge Davao" footer. A name several provinces share is the one in the province the text names,
else in the regional paper's own (`HOMES` in `sources/news.py`). A regional dateline ("LUNA, Apayao —") places
a headline first, except a column or a story on the impeachment, the Vice President or the Supreme Court; a national
desk's "MANILA, Philippines —" is ignored. A province or volcano in the title beats a dateline outside it, and in the text
the first place named wins, not where someone lives ("a resident of ..."). When an outlet's story of someone hurt or
arrested names no place in its feed, or a story's feed gives only a town or province, the program reads the article's
first lines for a closer one: at most 40 articles a pull, one
request a second per site, only where robots.txt allows, once each (the `articles` table keeps what was read). "Barangay Bulwang, Mabinay" puts a report on that barangay (`in_barangay`), from the official list of all 42,047
(`places-ph-barangays.txt`: PSA and NAMRIA's points, published by OCHA, CC BY-IGO,
https://data.humdata.org/dataset/cod-ab-phl), and beats a dateline from another town. A story
that still names no place goes on the Nationwide list, off the map. Social posts about the past and earthquake
posts that only relay a magnitude are dropped.

## How it works

```
ingest.py          the job list, pull() with the region filter, history months; also a CLI
region.py          the area kept: Philippine land plus the sea inside PAR
sources/           one module per family of feeds; parse_* functions are pure and tested, fetch_* do the network
  common.py        HTTP with retries, pulls that survive a dead feed (each, Partial), UTC time helpers, text helpers
  hazards.py       USGS, EMSC, EONET, GDACS, FIRMS, GVP, IFRC Alert Hub
  conflict.py      UCDP, ACLED (optional account)
  gdelt.py         GDELT 2.0 live and 1.0 history
  news.py          Google News Philippines and Philippine outlet feeds
  social.py        Mastodon, Bluesky, Reddit, Telegram, Facebook and Instagram; parse_capture for captured X, Instagram
                   and Facebook replies
  traffic.py       TomTom's live traffic tiles, decoded for the map
  keywords.py      search words shared by news and social
  places.py        coordinates in a post, else a Philippine place name
store.py           SQLite schema (WAL mode), topics, categories and evidence levels, history coverage, filters, queries
server.py          stdlib HTTP server: static/ plus /api/meta, /api/heatmap, /api/events, /api/status,
                   /api/traffic
collector.py       background threads in server.py: live pulls and history on request (server.py adds the captures thread)
core/              optional Playwright capture (needs requirements-playwright.txt, not stdlib-only):
  browser.py       persistent_browser_context(profile_dir, proxy=...): login survives across runs in the profile dir;
                   cdp_page(cdp_url): a tab in your own running Chrome
  interceptor.py   JsonResponseInterceptor(url_substrings, output_dir): saves matching JSON responses with UTC timestamp
                   names, plus a .meta.json sidecar (URL, status, method) each
  scroller.py      scroll_until_idle(page, interceptor): scrolls until 3 scrolls in a row capture nothing new,
                   waiting longer on slow pages
examples/capture_json.py  `python examples/capture_json.py <url> --match api --match data` (see its docstring)
static/            no build step, Leaflet + leaflet.heat from a CDN
  index.html       landing page (landing.css, landing.js; field.js draws the week as a chart)
  map.html         the map (app.css)
  chart.js         the Leaflet map and what is drawn on it: heat, points, neatline, lamp, bubbles
  status.js        the Sources panel, history progress and the Status tab
  app.js           the panel, report lists, popups, filters and the live refresh
  traffic.js       the live roads
  base.css         design tokens, type and evidence marks
  shared.js        small helpers: DOM, heat bands, dates, fetch (load it first)
  places.js        the Philippines' border, for framing, status and the landing chart
  countries.geojson  Natural Earth 1:50m borders (public domain): the Philippines and its neighbours
  fonts/           Atkinson Hyperlegible Next and Mono (SIL Open Font License, fonts/OFL-Atkinson.txt)
```

- **Stories:** reports from different outlets or posts about one event are one story: titles sharing 40% of their words
  (and the same numbers, if both have any), placed within 0.25° and timed within 36 hours. Official reports are never
  grouped. The heat, the bubbles and the type counts count stories; the reports list shows each story once, with how
  many sources carry it.
- `/api/heatmap` groups events into grid cells about 16 px wide at the requested zoom; the page draws them in six
  hard-edged density bands. Numbered bubbles give real counts for the 10 busiest areas; from zoom 6 each event is a point with its topic's symbol.
- `24h` is the last 24 hours, not the calendar day so far. Chip and grid counts follow the selected date range.
- The design system is in `DESIGN.md`. After changing `store.py`, restart `server.py`.

Tests: `python -m unittest -v`
