# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Analysts and responders who watch events in the Philippines as part of their work: journalists, NGO and relief staff, local disaster offices, security and risk teams.
They keep the map open for long stretches, scan for new activity, filter by kind of event and place, and open individual reports to check the original source.

## Product Purpose
Event Heat Map puts natural hazards, crime, conflict, protest, news headlines and public social media posts in the Philippines and its waters on one live map, so a person can see where activity is concentrating and read the reports behind it.
Success: a user spots a cluster, narrows it by category and time, and reaches the original source report in a few clicks.

## Positioning
- Every source in one place: official hazard feeds (USGS, EMSC, NASA EONET and FIRMS, GDACS, Smithsonian GVP, IFRC Alert Hub with PAGASA's warnings), GDELT news events, Philippine news headlines and social posts, each report linked to where it came from.
- Live: the ingester keeps pulling, and the open map refreshes itself.
- Deep history: backfill to 2000 and browse any date range.
- Free and keyless: Python standard library only, no paid APIs. Optional free accounts unlock Reddit.

## Operating Context
Runs locally: `python server.py` collects into `events.db` and serves the map at http://localhost:8000. Only reports in the Philippines and its waters (`region.py`) are kept.
Used on desktop for long monitoring sessions, and on phones for quick checks.

## Capabilities and Constraints
- Filters on two axes: what happened (natural hazards, conflict & security, civil unrest, crime & policing, general news, each with types) and how we know (official & measured, news headline, machine-coded news, social post). Plus date range (24 h, 7 days, 30 days, all or custom) and four named views.
- The heat layer is aggregated on the server per zoom. From zoom 6, events are also drawn as dots. "Reports in view" lists the newest 100 events in the current view.
- Machine-coded and keyword-matched sources (GDELT, headlines, social posts) are noisy, and places found from city names can be wrong. The UI must show the source and how each report was placed, and must not present these as verified.
- No build step: plain HTML, CSS and JS served from `static/`, with Leaflet and leaflet.heat from a CDN.

## Brand Commitments
The product name stays "Event Heat Map".

## Evidence on Hand
Live data in `events.db`. There are no users, testimonials or metrics; do not invent them.

## Product Principles
1. Source first: every mark on the map leads back to its original report.
2. Honest about confidence: label noisy and inferred data as such.
3. Scan before reading: density and recency should be readable at a glance, with details one click away.
4. Calm under long sessions: nothing flashes or demands attention without new information.

## Accessibility & Inclusion
Must work well on phones as well as desktop. Keyboard access, visible focus, reduced-motion support and readable contrast on a dark map.
