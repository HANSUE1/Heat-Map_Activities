---
version: 1
slug: "static-index-html"
primary_target: "static/index.html"
related_targets: ["static/countries.html","static/map.html"]
---

Scope: landing page at `/` (static/index.html). Visitor mode: Persuade. Related: static/countries.html (Operate, the 3D globe), static/map.html (the map, moved from index.html).

Audience: analysts, journalists, NGO and security staff meeting the tool for the first time, or returning to jump to a place.
Job: understand in seconds that this is one live map of every kind of event, honest about how each report is known, and get to a place on the map.
Action: enter the globe (primary), or search a country (working combobox in the first viewport). Secondary: open the whole live map.
Proof: live counts per evidence level from /api/meta and the live heat map itself. No testimonials, users or metrics exist; none are invented.
Constraints: no build step, Leaflet from CDN, the night console in DESIGN.md (dark, LED glow, Oxanium). The user's brief asks for an intro transition on load: experimental, fade-in and fade-out.

## Direction contract

THESIS: The opening is the product switching on: the world assembles in LEDs and the week's events light it up before a word is read.
OWN-WORLD: The night console (DESIGN.md). The hero is the LED world itself, kept on behind the headline after the intro.
STORY: A scan line opens on black; land dots switch on row by row out from the middle, built from the real country borders; the week's busiest places flare in the heat colours; the name decodes from noise; the name flies apart as the masthead, headline, actions and ticker fade up in order. Skip, a click or any key ends it; reduced motion shows only the settled frame; a CSS failsafe reveals the page if the scripts fail.
FIRST VIEWPORT: Masthead (Globe, Live map, Enter the globe). Headline with "how sure we are." lit in cyan, lede, Enter the globe and a country search, the live count with a green LED; the LED world fills the right and runs behind.
FORM: intro.js on a 2D canvas: land mask from countries.geojson rasterised at one pixel per LED, hotspots from /api/heatmap at zoom 5, glow sprites stamped with additive blending.
FINISH: intro captured at 0.25 to 5 s; phone and reduced-motion frames checked.
