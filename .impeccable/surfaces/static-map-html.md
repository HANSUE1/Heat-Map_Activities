---
version: 1
slug: "static-map-html"
primary_target: "static/map.html"
related_targets: ["static/countries.html","static/index.html"]
---

Scope: the whole UI, redesigned from scratch: static/map.html (Operate, primary), static/countries.html (Operate), static/index.html (Persuade landing). Replaces the dark floating-panel world.

Audience: analysts, journalists, NGO and security staff on long desk sessions in daylight, and responders checking on phones outdoors.
Task: scan what is happening where, narrow by topic, sourcing and time, read the newest reports, reach the original source.
Constraints: every existing function stays (map, topic and evidence filters, views, edit grid, time range, history, country picker and ?country=, sources health, live updates, phone use). No build step. Leaflet from CDN.

## Direction contract

THESIS: The map is a wire desk: reports move on the wire, the map shows where. Refuses the dark floating-panel dashboard with a neon accent.
OWN-WORLD: Light newsprint ground, white sheets, black ink type and rules (2px ink rule under the masthead), chrome strictly black and white; colour only in data (topic colours, heat ramp) and one flash red for live, new and urgent. Selection is inversion: black block, white type. Schibsted Grotesk, caps slugs with tracking, tabular figures.
STORY: The visitor sees the newest reports moving on the wire beside a light map, filters by desk (topic) and sourcing (evidence), opens a report, follows it to the source.
FIRST VIEWPORT: Masthead row: wordmark, nav (Live map, Countries), country search, time range, Live, Sources. Filter bar: desk toggles, sourcing toggles, view, Edit, Reset. Left column 420px: THE WIRE, report count and summary, wire items newest first. Right: light grey canvas map with heat, legend bottom-right.
FORM: Grounded direction 6 of 7 (wire-service newsroom), seed:0e9bcc06394e8ee0. Raised by ikeda-datamatics: chrome is pure black and white, colour belongs to data alone. Raised by botanical folio: every count and time sits on one tabular grid. Signature move: every report is a wire item, DATELINE (CITY, COUNTRY) — SLUG (type in caps) — time Z, with its sourcing named on the line; new items move onto the wire marked in flash red.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
