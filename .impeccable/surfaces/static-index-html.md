---
version: 1
slug: "static-index-html"
primary_target: "static/index.html"
related_targets: []
---

Scope: the landing page, static/index.html (Persuade), with landing.css, landing.js and field.js. Lives inside the Barangay Tarp world the map set (DESIGN.md); the map page keeps its own brief.

Audience: first-time visitors deciding whether to open the map (analysts, journalists, NGO and disaster-office staff in the Philippines), and people who want to run their own copy.
Task: understand in seconds that every report sits where it happened and that unplaced national news is kept apart, then open the live map; or copy the one command that runs it.
Constraints: live data only, never invented metrics or testimonials. Keep the Incoming reports row. No build step, no Leaflet on this page. Calm: no motion without new information.

## Direction contract

THESIS: The landing is the last 24 hours as a watch log: real reports down the page, each logged with its dateline and how it was placed, numbered against a chart. Refuses the hero-plus-feature-cards pitch and the stat-tile row.
OWN-WORLD: Barangay Tarp: night-blue ground, panels a step up, process yellow for the masthead band, the lit entry, its numeral, the current hour and the promise in the headline; magenta for live arrivals; extra-condensed black Archivo caps for the headline, section heads, hour marks and counts; yellow strips cut square across the ladder and Nationwide; the islands in dots with the day's heat in the six bands. Motion is data-driven: counts roll, share bars grow, the log unrolls in.
STORY: The visitor reads the headline, sees how today's reports were placed (five rungs, live counts), points at a log entry and watches the same numeral lamp its place on the chart, sees national news parked in its own Nationwide column, then opens the live map or copies python server.py.
FIRST VIEWPORT: 56 px top bar with Run your own and Open the live map. Left: display headline, lede, Open the live map (52 px, lamp) and Run your own. Right: the placement ladder, five rungs with live 24-hour counts. Under them the Incoming row; the log begins at the fold.
FORM: The Watch Log, position 1 of 3 (the roll's assigned lead). Signature move: hover or focus a numbered entry and its numeral lamps on the chart while the rest dim; raise: one numeral ties each entry to its place. seed:d518e623279761a1
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
