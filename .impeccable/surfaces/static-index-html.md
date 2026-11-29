---
version: 1
slug: "static-index-html"
primary_target: "static/index.html"
related_targets: ["static/countries.html","static/map.html"]
---

Scope: landing page at `/` (static/index.html). Visitor mode: Persuade. Related: static/countries.html (Operate, country picker), static/map.html (the map, moved from index.html).

Audience: analysts, journalists, NGO and security staff meeting the tool for the first time, or returning to jump to a place.
Job: understand in seconds that this is one live map of every kind of event, honest about how each report is known, and get to a place on the map.
Action: search a country (working combobox in the first viewport) or open the whole live map. Secondary: browse the clickable country map.
Proof: live counts per evidence level from /api/meta and the live heat map itself. No testimonials, users or metrics exist; none are invented.
Constraints: no build step, Leaflet from CDN, existing DESIGN.md world (graphite, six bands, topic colours, evidence shapes), system type stack.

## Direction contract

THESIS: The page is the map learning how it knows. Refuses the category default of a headline over a screenshot and a row of feature cards.
OWN-WORLD: Graphite ground, the live satellite heat map full-bleed and sticky behind everything, six hard-edged band ramp, evidence shapes (solid, ring, dashed ring, small ring) as the only iconography, text panels in the map's own panel material.
STORY: Visitor sees the world busy right now, reads that each report says how it is known, scrolls through the four evidence levels as the map adds each one, then picks a country or opens the map.
FIRST VIEWPORT: Full-bleed live heat map. Top-left: product mark and name, top-right "Open the live map". Left third, vertically centred: two-line headline, one sentence, country search combobox as the primary action with "Open the live map" beside it, then a live one-line count. Bottom edge: the four evidence shapes as a scroll cue.
FORM: Dealt structure 5 of 7 ("How we know" scroll story), seed:ac8450145dbbf97d. Signature interaction: scrolling adds one evidence level at a time to the live heat map, the step's count and shape lighting as it lands; reduced motion shows all levels at once.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
