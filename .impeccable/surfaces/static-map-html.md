---
version: 1
slug: "static-map-html"
primary_target: "static/map.html"
related_targets: ["static/countries.html","static/index.html"]
---

Scope: the whole UI, redesigned from scratch: static/map.html (Operate, primary), static/countries.html (Operate, the 3D globe), static/index.html (Persuade landing). Fifth world, Night Watch, replacing the night console (neon LED glow).

Audience: analysts, journalists, NGO and security staff on long night shifts in dim ops rooms; responders checking on phones.
Task: scan what is happening where, narrow by topic, sourcing and time, read the newest reports, reach the original source.
Constraints: every existing function stays (map, topic and evidence filters, views, edit grid, time range, history, country picker and ?country=, sources health, live updates, phone use). No build step. Leaflet from CDN. The 3D globe stays; the intro and the dive become short, quiet transitions (user's answer, 30 Nov 2026).

## Direction contract

THESIS: The map is a chart kept on night watch: dark-adapted and warm, and the lamp lights only what needs the eye. Refuses the category's dark dashboard with one neon accent and glowing panels.
OWN-WORLD: Warm black chart ground (#0d0a09), panels a step up (#17110f), chart-paper ink (#e6d9c8) in three levels, lamp red (#ff5a3c) for focus, current and today, amber for warnings; topics in a low-blue night set (amber, rose, brass, lilac, warm grey); heat runs maroon to chart-white. Atkinson Hyperlegible Next for everything, its Mono for times and counts. Square-ish 6 px corners, hairline rules, a graticule on the map. Nothing glows except the lamp pool.
STORY: The analyst opens the map at night level, scans warm density, hovers a report and the lamp pools on its place while every other row and mark dims one step; one click reaches the source.
FIRST VIEWPORT: Map page: 56 px top bar (mark and name, Live map and Globe, country search, time range, Night level dimmer, Live and sources). Left rail 288 px: What happened, How we know, view and type editor. The stored date range sits in the reports column's foot (one place on desktop and in the phone sheet, where the rail becomes a strip). Map between, graticule, legend bottom left. Right column 400 px: Reports, place line, status (level, three counts, the week at one fixed scale, today in lamp red), then the list.
FORM: Night Watch chart room, list position 7 of 7 (the roll). Signature move: the lamp pool on the map for the report under the eye, with focus dimming the rest; raises: one Night level custom property dims the whole page; panels snap to an 8 px cell; one type family; fixed-scale day columns. seed:b3ea63632cf2bac8
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
