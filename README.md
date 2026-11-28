# Event Heat Map

A heat map of world events: earthquakes, wildfires, satellite fire hotspots, storms, floods, volcanoes, protests, conflict and crime (from the news worldwide, from police data in five US cities, and from public social media posts).
You can filter it by date range and by category. It needs only Python 3.10+ and no packages.
If `certifi` is installed, ingest uses it for TLS.

```
python ingest.py     # pull the last 30 days of disasters and crime, and 7 days of GDELT news, into events.db (5-15 min)
python server.py     # open http://localhost:8000
```

For a live map, leave `python ingest.py --every 5` running next to the server. It does the full pull once, then pulls the last day again every 5 minutes.
The page re-loads the current view every 60 seconds, and it pauses while a popup is open or the tab is hidden.
Or re-run `ingest.py` every 15–60 min (Task Scheduler / cron). It is idempotent, so short windows are fine:
`python ingest.py --days 2 --gdelt-hours 1`. See `python ingest.py -h` for the other options.

## Sources

| Source | Categories | Notes |
|---|---|---|
| USGS | earthquake | M2.5+ by default (`--min-mag`) |
| NASA EONET | wildfire, storm, flood, volcano, drought, other | 30-day history. Events that EONET took from GDACS are stored under GDACS's own id, so they merge with the GDACS feed rows. |
| GDACS | storm, flood, volcano, drought, wildfire | Read from the static RSS feeds (`rss.xml` lists ongoing events, `rss_7d.xml` the last 7 days), not the SEARCH API, which is often overloaded. Earthquakes are skipped because USGS covers them. |
| NASA FIRMS | fire hotspot (satellite) | MODIS active-fire detections, confidence 80+. The public files cover 24 h, 48 h or 7 days only. Includes farm burns and gas flares, not only wildfires. |
| Smithsonian GVP | volcano | Weekly Volcanic Activity Report RSS, one row per volcano per week. |
| NWS (api.weather.gov) | flood, storm, wildfire, other | US only. Active Severe/Extreme alerts that carry a polygon (tornado, severe thunderstorm, flash flood). Zone-only alerts are skipped. |
| GDELT 2.0 events | protest (CAMEO 14), arrest (173), assault (18, split into kidnapping, sexual assault, homicide, bombing and other violence), armed clashes (19), mass violence (20) | Machine-coded from world news: the English stream plus the translingual stream (65 languages). Expect noise. Country-centroid locations are dropped. |
| City police portals (Socrata) | homicide, assault, sexual assault, kidnapping, robbery, burglary, theft, vehicle theft, fraud, vandalism/arson, drugs, weapons, other | Official incident reports from Chicago, San Francisco, Seattle, Dallas and Montgomery County MD. Mapped by keyword from each city's offense names (`CRIME_WORDS` in `ingest.py`). Non-crime reports such as lost property and collisions are dropped. Chicago runs about 7 days behind. |

| Google News search | disaster, protest/conflict and crime headlines | Headlines from thousands of outlets, through the news.google.com RSS search. One query per kind in 10 English editions (`GNEWS_EDITIONS`), about 100 newest items each. Kept when a word in `NEWS_WORDS` appears and a city is named. No key needed. |
| Outlet RSS feeds | same | BBC, Al Jazeera, Guardian, NYT, NPR, DW, France 24, UN News, ABC Australia, CBC. Add any RSS or Atom feed to `NEWS_FEEDS`. A dead feed is logged and skipped. |
| Mastodon (mastodon.social) | disaster, protest/conflict and crime posts | Public hashtag timelines (#earthquake, #protest, #shooting... see `SOCIAL_WORDS`), newest 40 per tag. No account needed. |
| Bluesky | same | Post search. Runs only when `BSKY_HANDLE` and `BSKY_APP_PASSWORD` (an app password, not your login password) are set. |
| Reddit | same | Post search, last week, NSFW skipped. Runs only when `REDDIT_CLIENT_ID` and `REDDIT_SECRET` (a "script" app from reddit.com/prefs/apps) are set. |
| Telegram | same | Web preview of public channels, about 20 newest posts each, kept if they use a search word. Runs only when `TELEGRAM_CHANNELS` is set, e.g. `channel1,channel2`. |

Headlines and social posts are placed by coordinates in the post (a map link or Telegram location share, shown as "geotagged"), otherwise by the biggest city named in the text, from the GeoNames list of cities over 15,000 people (`cities15000.txt`, downloaded once, about 3 MB).
Posts that name no city are dropped. The popup says which method placed each post. Name matching misses lowercase and non-Latin-script names, and it can pick a wrong town with the same name.

Not used: Facebook and Instagram (Meta has no public post search; its Content Library is for approved researchers) and X (search needs a paid API plan).
Also not used, because they need a sign-up: ACLED (conflict, account), UCDP GED (conflict, `x-ucdp-access-token`), ReliefWeb (approved `appname`).
Meteoalarm (EU weather warnings) has no coordinates, only region codes.

## How it works

- `store.py` holds the SQLite schema, the shared category taxonomy, filter validation and queries.
  `/api/heatmap` groups events into grid cells about 4 px wide at the requested zoom, so the browser never receives raw points at a global view.
- `server.py` is a stdlib HTTP server that serves `static/` and `/api/meta`, `/api/heatmap` and `/api/events`.
- `static/index.html` is a Leaflet + leaflet.heat page. Its "Reports in view" list shows the newest 100 events in the current view at any zoom. From zoom 6 it also draws events as dots. News titles come from the article URL slug.
- After you change `store.py` or pull new code, restart `server.py`: it loads the category list once at start.

Tests: `python -m unittest -v`
