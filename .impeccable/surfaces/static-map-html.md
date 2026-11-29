---
version: 1
slug: "static-map-html"
primary_target: "static/map.html"
related_targets: ["static/countries.html","static/index.html"]
---

Scope: the whole UI, redesigned from scratch: static/map.html (Operate, primary), static/countries.html (Operate, the 3D globe), static/index.html (Persuade landing). Fourth world, from an explicit brief: dark mode with LED glow, a landing intro sequence, a 3D globe dashboard with a dive into each country's report. Replaces the riso atlas.

Audience: analysts, journalists, NGO and security staff on long desk sessions in daylight, and responders checking on phones outdoors.
Task: scan what is happening where, narrow by topic, sourcing and time, read the newest reports, reach the original source.
Constraints: every existing function stays (map, topic and evidence filters, views, edit grid, time range, history, country picker and ?country=, sources health, live updates, phone use). No build step. Leaflet from CDN.

## Direction contract

THESIS: A night console: the world as a dark instrument where light means activity. The user's brief pins it: dark mode throughout, glowing LED indicators for data, status and interaction, an intro sequence, an interactive 3D globe with country borders and a high-energy zoom into a country's report.
OWN-WORLD: Near-black ground (#04060c), deep navy panels, pale type. LEDs: cyan for interaction and selection, green for live and healthy, magenta for new, amber and red for warnings. Heat bands run dim to bright (indigo to white-hot): brighter is more. Oxanium, squared and instrument-like; letter-spaced capitals for labels; mono for times. Panel corners ticked in cyan like a bezel.
STORY: On the landing, a scan line opens, the world assembles in LEDs from the real borders, the week's hotspots flare, the name decodes, and the page fades up with the LED world behind it. On the globe, land is lit in dots by activity, the busiest places rise as light spikes and pulse; selecting a country swings the globe to face it, dives through a burst of light to its name, and the country report surfaces out of the dark.
FIRST VIEWPORT: Globe page: masthead, the globe centre stage on a deep-space glow, Global status panel left (total, topics with LEDs and lit bars, scale), Most active list and search right, hint at the foot. Report page: masthead with search, time, Live LED, sources LED; the dark map edge to edge with filters, reports and legend floating.
FORM: Chosen to fulfil the brief. globe.gl (three.js) from a CDN for the globe, hex-dot land for the LED look. Signature moves: the LED world intro and the dive.
FINISH: screenshots at 1440 and 390 wide, the intro and dive captured frame by frame, the detector run (glow and pulse findings are the brief's own LEDs), DESIGN.md rewritten.
