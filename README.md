# Event Heat Map

A heat map of world events: earthquakes, wildfires, satellite fire hotspots, storms, floods, volcanoes, official severe-weather warnings, protests, conflict and crime (from the news worldwide, from police data in five US cities, and from public social media posts, including Facebook pages and Instagram accounts you list).
You can filter it by date range, by what happened (topic) and by how we know (evidence). It needs only Python 3.10+ and no packages.
If `certifi` is installed, ingest uses it for TLS.

```
python server.py     # open http://localhost:8000
```

`http://localhost:8000` is the landing page: the week drawn as a night chart, with the busiest place of the week marked, then search a country, watch the newest reports run along the ticker, or choose a sourcing level to see only its reports on a world map. `/countries.html` is a 3D globe you can turn, with each country's land lit brighter the more it reported in the last 7 days; selecting a country (or a row in its list, or a search) turns the globe to it and opens its report, which starts with the country's status: today's report activity against the week's average, reports per day and per topic. A country searched on the landing opens on the globe, which turns to it (`/countries.html?focus=PH`). Borders are Natural Earth 1:50m, so small countries such as Singapore and Malta are there too. `/map.html` is the map itself (`/map.html?country=PH` opens it framed on one country, with its border outlined). Pointing at a report lights its place on the map. The Night level control in the top bar darkens every page for dim rooms and is remembered per browser.

That is all. The server collects the data itself:

- **Live:** on start it catches up from the newest stored event (an empty database gets the last 30 days of hazards and crime and 7 days of news), then pulls every source every 5 minutes (police portals hourly). The page reloads the view every 60 seconds and pauses while a popup is open.
- **History:** pick a range older than 30 days and the server fetches those months (USGS earthquakes, NASA EONET events, Google News headlines), newest month first. A progress bar under the dates shows how far it is, and the map fills in as months arrive. Each month is fetched once.
- **Sources** (the `17/20` pill in the panel header; its dot turns red when a feed fails): every feed, what it records, how many events its last pull stored, and its error if it failed.

`python server.py --no-collect` serves the map without collecting. `ingest.py` still works on its own for one-off pulls, scheduled pulls or heavy history.

### History

Going back to 2000 takes about 30 minutes (970 month requests). The heavy archives are not fetched automatically; add them with:

```
python ingest.py --since 2013-04-01 --history gdelt,police   # news events (GDELT) and US city police reports
```

Both work one calendar month at a time, newest first, so a stopped run still has the recent years. Months already stored are skipped.

| Source | History from | Cost |
|---|---|---|
| `usgs` | 1900s | 1 request a month. M2.5+ is ~25k quakes a year; use `--min-mag 4.5` for a smaller store. |
| `eonet` | ~2000, sparse before 2015 | 1 request a month |
| `google-news` | whatever Google indexed; thin before ~2005 | 3 requests a month, US edition only |
| `police` | Chicago 2001, Seattle 2008, Dallas 2014, Montgomery MD 2016, SF 2018 | Millions of rows, ~4 GB of downloads |
| `gdelt` | April 2013 (daily files with article links) | ~10 MB download a day, ~50 GB for the full archive. Only events covered by 10+ articles are kept, one per article and category (~4.5k a day). |

No history: FIRMS (needs a MAP_KEY), GDACS, NWS, GVP, Mastodon, Telegram, Reddit, Facebook, Instagram. A long range over a large backfill makes each map pan slower, because SQLite scans every stored row in range.

## Dates and what each report holds

The map shows times in your computer's time zone, and the date range means your local days. Each report says what its time is, because sources record different moments:

| Shown as | Meaning | Sources |
|---|---|---|
| Happened | when the event itself took place | USGS, EMSC, GDACS, police, ACLED |
| Last observed / Detected | when a satellite or agency last saw it | EONET, FIRMS |
| Issued | when a warning was published | NWS, IFRC Alert Hub |
| Reported / Published / Posted | when an article or post appeared | GDELT, Google News, outlet feeds, social posts |

Some sources only know the day (ACLED, GDELT history, police records with no time, EONET and GDACS wildfires) or the week (GVP volcano reports). Those show the date with "time not given", not an invented time.
US police times use daylight saving, and Dallas's separate date and time fields are combined. GDELT drops articles that look back at events more than 7 days old, and keeps only each article's main event.

Each report also carries, when the source has it: place and country, severity (magnitude, alert level, intensity), deaths, who was involved (actors, the issuing agency, the outlet or account), the source's own description, and how it was located: the source's exact point, the centre of an area, or a city named in the text (approximate).

## Topics and evidence

Every report is filed twice:

- **What happened**, its topic and type: Natural hazards (earthquake, wildfire, fire hotspot, storm, flood, volcano, drought, other), Conflict & security (armed clashes, mass violence, bombing / explosion), Civil unrest (protest, riot), Crime & policing (13 police offence types plus arrest / detention) and General news (headlines that name a place but no crisis word).
- **How we know**, its evidence level, set from the source: Official & measured (agencies, sensors, police records, ACLED), News headline (Google News and outlet feeds), Machine-coded news (GDELT) and Social post. On the map: solid dot official, ring headline, dashed ring coded news, small ring post.

Headlines and posts are filed under the topic of the word that found them (`NEWS_WORDS` in `sources/keywords.py`: a "flood" headline is a flood, a "shooting" post is an assault), so one topic chip shows every report about it, and the evidence chips decide how much of it to trust. The panel's **View** menu has four starting points: All reports, Disasters in the last 24 h, Official sources only, and Conflict and unrest. **Edit** opens a grid of every type against the four evidence levels, with counts.

Updating from schema v2 refiles the stored rows in place (a few seconds on start, nothing is downloaded again). Updating from an older version moves the old rows to a table `events_v1` in `events.db` and collects everything again in the new format. Once the map looks right you can delete that table: `sqlite3 events.db "DROP TABLE events_v1; VACUUM"`.

## Sources

| Source | Types | Notes |
|---|---|---|
| USGS | earthquake | M2.5+ by default (`--min-mag`) |
| EMSC (seismicportal.eu) | earthquake | Quakes USGS does not list, mostly Europe and the Mediterranean. EMSC's copies of USGS solutions, and its own solution of a quake USGS also has (within 2 min and ~1 degree), are dropped. |
| NASA EONET | wildfire, storm, flood, volcano, drought, other | 30-day history. Events that EONET took from GDACS are stored under GDACS's own id, so they merge with the GDACS feed rows. |
| GDACS | storm, flood, volcano, drought, wildfire | Read from the static RSS feeds (`rss.xml` lists ongoing events, `rss_7d.xml` the last 7 days), not the SEARCH API, which is often overloaded. Earthquakes are skipped because USGS covers them. |
| NASA FIRMS | fire hotspot (satellite) | MODIS active-fire detections, confidence 80+. The public files cover 24 h, 48 h or 7 days only. Includes farm burns and gas flares, not only wildfires. |
| Smithsonian GVP | volcano | Weekly Volcanic Activity Report RSS, one row per volcano per week. |
| NWS (api.weather.gov) | flood, storm, wildfire, other | US only. Active Severe/Extreme alerts that carry a polygon (tornado, severe thunderstorm, flash flood). Zone-only alerts are skipped. |
| IFRC Alert Hub (alerthub.ifrc.org) | storm, flood, wildfire, other | Official CAP warnings from national weather and hazard agencies worldwide, Severe and Extreme only. Placed by the warning's polygon or circle, or by its province when only one is named; country-wide alerts are skipped. US alerts come from NWS instead. |
| ACLED (acleddata.com) | armed clashes, mass violence, protest, riot | Optional: a free myACLED account with API access, set `ACLED_EMAIL` and `ACLED_PASSWORD`. Battles and explosions are armed clashes, violence against civilians is mass violence, protests and riots are protest. Updated weekly, dated by day. Region-level locations are dropped. Non-commercial use only; the map credits ACLED as its terms ask, and their terms limit publishing raw events, so check them before you share the map publicly. |
| GDELT 2.0 events | protest (CAMEO 14), riot (145), arrest (173), assault (18, split into kidnapping, sexual assault, homicide, bombing and other violence), armed clashes (19), mass violence (20) | Machine-coded from world news: the English stream plus the translingual stream (65 languages). Expect noise. Country-centroid locations are dropped. |
| City police portals (Socrata) | homicide, assault, sexual assault, kidnapping, robbery, burglary, theft, vehicle theft, fraud, vandalism/arson, drugs, weapons, other | Official incident reports from Chicago, San Francisco, Seattle, Dallas and Montgomery County MD. Mapped by keyword from each city's offense names (`CRIME_WORDS` in `sources/police.py`). Non-crime reports such as lost property and collisions are dropped. Chicago runs about 7 days behind. |

| Google News | any type, by the word in the headline; other news | Headlines from thousands of outlets, through news.google.com RSS: one search per kind plus the top stories, world and national sections, in 10 English editions (`GNEWS_EDITIONS` in `sources/news.py`). Every headline that names a city is kept: one with a word in `NEWS_WORDS` (`sources/keywords.py`) gets that kind, the rest go to "Other news". History uses the searches only. No key needed. |
| Outlet RSS feeds | same | 103 feeds, read in parallel. World: BBC (top stories, World, every world region, UK, England, Scotland, Wales, Northern Ireland, science, business, politics, health, technology: 19 sections stored as one source, so a story in two sections is one report), Al Jazeera, Guardian, NYT, NPR, DW, France 24, UN News, ABC Australia, CBC, Sky News, Euronews, Irish Times, El País, Meduza, Global Voices. US: CBS, ABC, NBC, Fox, Washington Post, LA Times. Philippines: Rappler, Inquirer (national and regions), GMA, Philstar, Manila Times, MindaNews, Interaksyon, Bombo Radyo. Rest of Asia-Pacific: Times of India, The Hindu, NDTV, Hindustan Times, Indian Express, Dawn, Express Tribune, SCMP, Japan Times, Yonhap, Korea Herald, Korea Times, Taipei Times, VnExpress, Malay Mail, Antara, CNA, Straits Times, Bangkok Post, ABC Australia Just In, Sydney Morning Herald, NZ Herald, RNZ. Middle East and Ukraine: Times of Israel, Haaretz, Arab News, The National, Middle East Eye, Iran International, Daily Sabah, Hurriyet Daily News, Kyiv Independent, Ukrainska Pravda, Ukrinform. Europe: ANSA, RFI, Politico Europe, The Local. Africa: Africanews, AllAfrica, Premium Times, Punch, Vanguard, Daily Nation, The Standard, The EastAfrican. Americas: MercoPress, Buenos Aires Times and Herald, Mexico News Daily, Colombia Reports, Rio Times, Jamaica Gleaner. And ReliefWeb's disaster pages. Add any RSS or Atom feed to `NEWS_FEEDS` in `sources/news.py`. A dead feed is logged and skipped. Inquirer writes Manila time labelled UTC, so its times are corrected (`LOCAL_AS_UTC`). |
| Mastodon (mastodon.social, mastodon.online, mas.to) | any type, by the word in the post | Public hashtag timelines (#earthquake, #protest, #shooting... see `SOCIAL_WORDS`), newest 40 per tag. Accounts marked as bots are skipped (mostly mirrors of USGS and NWS, which the map has first-hand). No account needed. |
| Bluesky | same | Post search on the public AppView, last hour, up to 100 posts per word. Skips accounts labelled bot and posts whose authors hide them from logged-out viewers. No account needed; if the public search is refused and `BSKY_HANDLE` and `BSKY_APP_PASSWORD` (an app password, not your login password) are set, it searches logged in. |
| Reddit | same | Post search, last week, NSFW skipped. Runs only when `REDDIT_CLIENT_ID` and `REDDIT_SECRET` (a "script" app from reddit.com/prefs/apps) are set. |
| Telegram | same | Web preview of public channels, about 20 newest posts each, kept if they use a search word. Runs only when `TELEGRAM_CHANNELS` is set, e.g. `channel1,channel2`. |
| Facebook pages, Instagram accounts (feeds) | same | Meta has no public post search, so only pages you list are read, as RSS or Atom feeds made by a bridge: RSS.app or FetchRSS (paid tiers), or a self-hosted RSS-Bridge or RSSHub with a logged-in cookie. Free public bridge instances were broken when tested. Set `FACEBOOK_FEEDS` and/or `INSTAGRAM_FEEDS` to comma-separated feed URLs. Posts are kept if they use a search word; the page name comes from the feed title. |
| Instagram (Graph API) | same | Official and free: Business Discovery reads public **business and creator** accounts (not personal ones), newest 50 posts each. You need your own Instagram professional account linked to a Facebook page, and a Facebook app user token with `instagram_basic` and `pages_read_engagement`. Set `IG_USER_ID` (your Instagram account's id), `IG_TOKEN` and `INSTAGRAM_ACCOUNTS` (e.g. `pagasa.dost,mmda`). |

Headlines and social posts are placed by coordinates in the post (a map link or Telegram location share, shown as "geotagged"), otherwise by the biggest city named in the text, from the GeoNames list of cities over 15,000 people (`cities15000.txt`, downloaded once, about 3 MB).
Posts that name no city are dropped. The popup says which method placed each post. Social posts about the past are dropped too: ones that say "years ago", "anniversary" or "on this day", or cite an earlier year than the post's own (this also drops a current event compared with an older one). Name matching misses lowercase and non-Latin-script names, and it can pick a wrong town with the same name.

Not used:

- Facebook and Instagram search (Meta has no public post search; its Content Library is for approved researchers; reading any Facebook page by API needs Meta's Page Public Content Access review). Listed pages and accounts are read instead, see above. X (search needs a paid API plan).
- Feeds that failed when tested: AP, ABS-CBN, Manila Bulletin, PNA, SunStar, News24, USA Today, Telegraph, Guardian Nigeria, HKFP (refuse or paywall automated requests); The Independent, VOA, Ghanaweb, Kathmandu Post, Daily Star BD (malformed XML); CNN, NHK (stale).
- UCDP GED (needs an `x-ucdp-access-token`) and ReliefWeb (needs an approved `appname`, and its reports carry a country, not a place).
- LiveUAMap (no public API, refuses automated requests), CityAlert.live, CrimeoMeter (paid API), CityPulse (not real-time), World Monitor (no feed).
- RSOE EDIS and the Global Flood Monitor (no public data feed), Google Flood Hub (API needs approval).
- NASA Worldview, GWIS and Watch Fire: satellite imagery, or the same fire detections NASA FIRMS already supplies.
- alert-hub.org: replaced by the IFRC Alert Hub above.
Meteoalarm (EU weather warnings) has no coordinates, only region codes.

## How it works

```
ingest.py          the job list, pull(), history months; also a CLI for one-off and heavy pulls
sources/           one module per family of feeds; parse_* functions are pure and tested, fetch_* do the network
  common.py        HTTP with retries, UTC time helpers, text helpers
  hazards.py       USGS, EMSC, EONET, GDACS, FIRMS, GVP, NWS, IFRC Alert Hub
  conflict.py      ACLED (optional account)
  police.py        city police portals
  gdelt.py         GDELT 2.0 live and 1.0 history
  news.py          Google News and outlet RSS headlines
  social.py        Mastodon, Bluesky, Reddit, Telegram, Facebook and Instagram
  keywords.py      search words shared by news and social
  places.py        coordinates in a post, else a GeoNames city name
store.py           SQLite schema (WAL mode), topics, categories and evidence levels, history coverage, filters, queries
server.py          stdlib HTTP server: static/ plus /api/meta, /api/heatmap, /api/events, /api/status
collector.py       background threads in server.py: live pulls and history on request
region.py          the area kept: Philippine land plus the sea inside PAGASA's Area of Responsibility; every pull drops
                   reports outside it and skips US-only feeds. REGION = None keeps the whole world again
static/            no build step, Leaflet + leaflet.heat and globe.gl (three.js) from a CDN
  index.html       landing page (landing.css, landing.js, field.js draws the week as a chart)
  countries.html   the 3D globe country picker (countries.css, countries.js)
  map.html         the map (app.css, app.js)
  base.css         design tokens, type, evidence marks and the Night level shared by all three
  shared.js        small helpers shared by all three: DOM, heat bands, dates, fetch (load it first)
  places.js        country search, borders and framing shared by all three
  countries.geojson  Natural Earth 1:50m borders (public domain), trimmed to iso, name and shape
  fonts/           Atkinson Hyperlegible Next and Mono, variable, Latin and Latin Extended (SIL Open Font License, fonts/OFL-Atkinson.txt)
```

- `/api/heatmap` groups events into grid cells about 16 px wide at the requested zoom, so the browser never receives raw points at a global view. The page draws them in six hard-edged density bands.
- The heat colours are relative to the busiest place in view, so numbered bubbles show the real event count per area for the selected range. Select one to zoom in.
- The map page is the country report, dark: the map fills the window and three panels float on it: filters top left (topics and sourcing toggles), the reports on the right (newest 100 in view, each with place and type, the headline, time in UTC and its sourcing; view, Edit and Reset under the summary) and the legend bottom left. The masthead holds search, time range, Live and Sources. On phones the reports panel is a bottom sheet: swipe its header or use the chevron to go between peek, half and full height.
- Count bubbles label only the 10 busiest areas in view; smaller rings show their count on hover. From zoom 6 the map draws events as dots instead of bubbles. In live mode, reports that arrived since the last refresh are marked New.
- Chip and grid counts follow the selected date range.
- `24h` is the last 24 hours (the API's `hours=24`), not the calendar day so far.
- The design system is recorded in `DESIGN.md`.
- After you change `store.py` or pull new code, restart `server.py`: it loads the category list once at start.

Tests: `python -m unittest -v`
