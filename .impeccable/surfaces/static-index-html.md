---
version: 1
slug: "static-index-html"
primary_target: "static/index.html"
related_targets: ["static/app.css","static/app.js"]
---

# Surface: map (static/index.html)

Mode: Operate. Users: analysts and responders on long monitoring sessions, desktop first, phone for quick checks.
Task: spot where activity concentrates, narrow it by time and category, open the report behind it.
Constraints: no build step, Leaflet + leaflet.heat, keyless sources; noisy sources must be labelled as such.

## Direction contract

THESIS: Density read as discrete intensity bands, like a seismic intensity map, not a soft rainbow blur. Refuses the default dark dashboard with one neon accent and glowing edges.

OWN-WORLD: Graphite ground (cool near-black, faint blue tint), hairline 1px rules, no glass blur. One banded ramp, cobalt, cyan, mint, lime, amber, red, owns the data. Category colours are a separate muted set. Numbers set in tabular monospace columns because they are measurements. System UI sans for text.

STORY: The user sees where bands peak, sets a range, toggles layers, opens a report, follows the source link. In live mode, reports that arrived since the last refresh are stamped NEW and stay stamped until the next refresh.

FIRST VIEWPORT: Full-bleed dark map with labels drawn above the heat. Left: a 360px panel: name and live state, time range, then tabs for Layers and Reports. Bottom right: the intensity scale strip with six bands, the events-in-view count and the zoom hint. Zoom controls top right. Phone: the panel becomes a bottom sheet and the scale moves to the top.

FORM: Intensity bands, grounded candidate 4 of 7 (after Earth at night, storm-forecast graphics, OCHA situation-report maps). Raises: from the ticket wallet, new reports stamp NEW and nothing silently appears. From the data field, all counts in aligned tabular monospace. From the bitmap specimen, one category mark at every scale: the same dot in the legend, the list and on the map. seed:1e8ae2f9c6d4983c

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
