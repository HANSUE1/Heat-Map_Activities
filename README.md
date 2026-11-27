# Event Heat Map

A heat map of world events: earthquakes, wildfires, satellite fire hotspots, storms, floods, volcanoes, protests and violence reported in the news.
You can filter it by date range and by category. It needs only Python 3.10+ and no packages.
If `certifi` is installed, ingest uses it for TLS.

```
python ingest.py     # pull the last 30 days of disasters and 24 h of GDELT news into events.db (takes a few minutes)
python server.py     # open http://localhost:8000
```

Re-run `ingest.py` every 15–60 min (Task Scheduler / cron) to keep it fresh. It is idempotent, so short windows are fine:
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
| GDELT 2.0 events | protest (CAMEO 14), assault (18), armed clashes (19), mass violence (20) | Machine-coded from world news: the English stream plus the translingual stream (65 languages). Expect noise. Country-centroid locations are dropped. |

Not used, because they need a sign-up: ACLED (conflict, account), UCDP GED (conflict, `x-ucdp-access-token`), ReliefWeb (approved `appname`).
Meteoalarm (EU weather warnings) has no coordinates, only region codes.

## How it works

- `store.py` holds the SQLite schema, the shared category taxonomy, filter validation and queries.
  `/api/heatmap` groups events into grid cells about 4 px wide at the requested zoom, so the browser never receives raw points at a global view.
- `server.py` is a stdlib HTTP server that serves `static/` and `/api/meta`, `/api/heatmap` and `/api/events`.
- `static/index.html` is a Leaflet + leaflet.heat page. From zoom 8 it also draws individual events, with links to their sources.

Tests: `python -m unittest -v`
