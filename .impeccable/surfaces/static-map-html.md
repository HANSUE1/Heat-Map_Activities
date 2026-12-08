---
version: 1
slug: "static-map-html"
primary_target: "static/map.html"
related_targets: ["static/index.html"]
---

Scope: the whole UI: static/map.html (Operate, primary) and static/index.html (landing, its own brief for structure). Barangay Tarp, replacing Night Watch (warm black chart, red lamp) on 8 Dec 2026. Philippines only.

Audience: analysts, journalists, NGO, disaster-office and security staff watching the Philippines on long night shifts in dim ops rooms; responders checking on phones.
Task: scan what is happening where, narrow by topic, sourcing and time, read the newest reports, reach the original source.
Constraints: map, topic and evidence filters, views, edit grid, time range, history, the Philippines' status, sources health, live updates, Nationwide shelf, phone sheet. No build step. Leaflet from CDN. Dark (pinned by the user). Motion only when real data changes or the user acts (user's choice: live-data motion).

## Direction contract

THESIS: Every place speaks like a barangay tarpaulin: the place in view is announced in huge condensed caps, and news arrives as printed strips. Refuses the grey dashboard with one neon accent and stat tiles.
OWN-WORLD: Night tarp blue ground (#0a1330), panels a step up (#13204a); process yellow (#ffd21f) owns the top bar, focus, the chosen control and the place headline; process magenta (#e5007e) marks what just arrived; cyan, orange, violet, green topic set; heat runs blue to cyan to yellow to white. One family, Archivo: extra-condensed black caps for headlines, place names and counts, normal width for reading. 4 px corners, hairline rules.
STORY: The analyst opens the map, reads the place headline and the heat, watches a new report unroll in magenta at the top of the list while a ripple marks its place, points at a row and the map lights that place.
FIRST VIEWPORT: 56 px process-yellow bar (name, Live map, time range, Live, sources). Left rail 288 px on night blue: What happened, How we know, View. Map between. Right column 400 px: the place headline in giant condensed caps with its count, status, Nationwide, then the reports.
FORM: Barangay Tarp, grounded list position 7 of 7 (the roll's assignment; user delegated the pick). Signature move: the place headline plus the magenta arrival strip and map ripple. Raises: one control eases the whole heat (variable type specimen); one face at many sizes (Emigre); nothing labelled twice (catalog sleeve); phones page report by report (vertical feed); cancelled, not vanished, kept for when expiry data exists (ticket wallet). seed:aff9a9e11a588b6f
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
