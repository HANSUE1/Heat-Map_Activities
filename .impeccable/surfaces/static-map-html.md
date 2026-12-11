---
version: 1
slug: "static-map-html"
primary_target: "static/map.html"
related_targets: ["static/index.html"]
---

Scope: the whole UI: static/map.html (Operate, primary) and static/index.html (landing, its own brief for structure). Night Chart, replacing Barangay Tarp (yellow bar, navy, condensed caps) on 12 Dec 2026 at the user's request: the loud yellow and navy had to go. Dark stays (pinned). Layout open. Philippines only.

Audience: analysts, journalists, NGO, disaster-office and security staff watching the Philippines on long shifts in dim rooms; responders checking on phones.
Task: scan what is happening where, narrow by topic, sourcing and time, read the newest reports, reach the original source.
Constraints: map, topic and evidence filters, views, edit grid, time range, history, the Philippines' status, sources health, live updates, Nationwide shelf, phone sheet. No build step. Leaflet from CDN. Dark. Motion only when real data changes or the user acts.

## Direction contract

THESIS: The archipelago read as a nautical chart at night: deep-water ground, heat in depth tints, new reports overprinted in chart magenta like a notice to mariners. Refuses the grey dashboard with one neon accent and the poster shout of the old tarp.
OWN-WORLD: Deep-water petrol ground (#071a21), panels a step up (#0a1e25, #0c2129), hairline rules (#1c3a44); chart white ink (#e6eee9); chart magenta (#e0479e) only for what is new and the pointer's ticks; chosen control is chart white with deep-water text; heat runs depth tints #123c4a, #1f6f7a, #3fa79b, #9fd8b0, #f0e6a8, #fffaf0. Atkinson Hyperlegible Next for reading, Atkinson Hyperlegible Mono for counts, times, coordinates (soundings). 6 px corners.
STORY: The analyst reads the place and its conditions in the chart's title block, sees heat in depth tints, watches a new report overprint in magenta on the map and at the top of the feed, points at a topic and its dots burn while the rest dim, points at a row and the map marks its place.
FIRST VIEWPORT: 52 px deep-water top bar (name, time range, live, sources). Filter rail 248 px left (What happened, How we know, View). Map in the middle, framed by a graduated lat/lon neatline with the pointer's position ticked in magenta; title block bottom-left (place, count, condition, today, avg, 7-day spark); legend bottom-right with heat strength. Right panel 392 px with tabs Reports, Status, Nationwide; guide words under the tabs.
FORM: Night Chart, grounded list position 3 of 7 (the roll's assignment). Signature move: the graduated neatline with magenta pointer ticks, and magenta notices for new reports. Raises: guide words naming the span in view (lexicon); panels collapse by declared priority (console); the chosen line burns brightest (transit); the map owns the field, nothing labelled twice (catalog sleeve); one control eases the whole field (specimen). seed:9d212155ebd029c9
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
