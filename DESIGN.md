---
name: Event Heat Map
description: Live world map of hazards, crime, conflict, headlines and social posts, drawn as intensity bands.
colors:
  graphite-ground: "#0a0d12"
  panel: "rgba(14, 18, 25, .97)"
  raised: "#171c25"
  sunken: "#07090d"
  hairline: "#222a36"
  hairline-strong: "#323c4b"
  text: "#e8ecf2"
  muted: "#9aa6b8"
  signal-cyan: "#4cc9ff"
  band-1-cobalt: "#2b5cff"
  band-2-cyan: "#00b8ff"
  band-3-mint: "#2ee6a6"
  band-4-lime: "#d9f542"
  band-5-amber: "#ffab2e"
  band-6-red: "#ff3b5c"
  topic-hazards: "#f0a35e"
  topic-conflict: "#c792ea"
  topic-unrest: "#7fdbca"
  topic-crime: "#f07178"
  topic-news: "#82aaff"
typography:
  title:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, sans-serif"
    fontSize: "15px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  meta:
    fontFamily: "Segoe UI Variable Text, Segoe UI, system-ui, -apple-system, Helvetica Neue, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
  data:
    fontFamily: "Cascadia Mono, SF Mono, ui-monospace, Menlo, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
rounded:
  xs: "2px"
  sm: "4px"
  md: "6px"
  lg: "8px"
  panel: "12px"
  pill: "999px"
spacing:
  xs: "2px"
  sm: "8px"
  md: "12px"
  lg: "14px"
components:
  panel:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.text}"
    rounded: "{rounded.panel}"
    width: "360px"
  segment:
    backgroundColor: "{colors.sunken}"
    textColor: "{colors.muted}"
    rounded: "{rounded.md}"
    padding: "6px 0"
  segment-selected:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.text}"
  topic-chip:
    backgroundColor: "{colors.sunken}"
    textColor: "{colors.muted}"
    rounded: "{rounded.pill}"
    padding: "4px 10px 4px 9px"
  topic-chip-on:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.text}"
  date-input:
    backgroundColor: "{colors.sunken}"
    textColor: "{colors.text}"
    typography: "{typography.data}"
    rounded: "{rounded.md}"
    padding: "6px 8px"
  tag-new:
    backgroundColor: "{colors.band-4-lime}"
    textColor: "{colors.graphite-ground}"
    rounded: "{rounded.sm}"
    padding: "1px 5px"
  live-chip:
    textColor: "{colors.band-3-mint}"
    rounded: "{rounded.pill}"
    padding: "3px 9px 3px 8px"
---

# Design System: Event Heat Map

## Overview

A working map for analysts and responders on long monitoring sessions. Density is read the way a seismic intensity map is read: six discrete bands rather than a soft blur, so "how busy" has an answer at a glance.
The shell is graphite with 1px hairlines and almost no ornament. Colour does three jobs only: the band ramp owns density, five muted topic colours own what happened, four shapes own how we know, and signal cyan owns focus and selection.
Numbers are measurements, so they are set in tabular monospace and line up in columns.

## Colors

### Primary
- **Band ramp** (`band-1-cobalt` to `band-6-red`): the only colours allowed to mean density. The heat layer gradient is built from these six tokens with hard stops, and the scale strip shows the same six.

### Secondary
- **Topic marks** (`topic-hazards`, `topic-conflict`, `topic-unrest`, `topic-crime`, `topic-news`; CSS `--t-*`): one colour per topic (what happened), the same on the map, the topic chips, the grid and the feed.
- **Evidence marks** (how we know) are shapes, not colours: solid dot official & measured, ring news headline, dashed ring machine-coded news, small ring social post. On the map and in the feed the shape takes the topic colour; on chips and grid heads it is text or muted.

### Tertiary
- **Signal cyan** (`signal-cyan`): focus rings, checkboxes, links, the active bubble border and text selection.

### Neutral
- `graphite-ground` is the map and page ground. `panel`, `raised` and `sunken` are the three surface steps. `hairline` and `hairline-strong` are the only rule colours. `muted` is secondary text (about 7:1 on the panel).

### Named Rules
- **The Band Rule:** density is never drawn in a smooth gradient. Six bands, hard edges, same order everywhere.
- **The One Mark Rule:** a topic has one colour and an evidence level one shape, identical at every size and place. Colour never encodes evidence.

## Typography

System UI sans for all text: the Operate surface reads best in the platform's own face. Monospace only for data: counts, dates, times and code.

### Hierarchy
- Title 15px / 650. Body 14px. Meta, controls and tags 12–13px; nothing below 12px. Section labels ("Reports in view") 12px / 600, muted.

## Layout

- Map: Esri satellite imagery, dimmed so the bands read on top, with place labels above the heat. One world only: no repeated copies, panning stops at the edges, and the minimum zoom keeps the world filling the window.
- Desktop: full-bleed map. Floating 360px full-height panel top-left: header (title and status, source health, Live, fold), a fixed filter block (View menu, time range, "What happened" with five topic chips, "How we know" with four evidence chips, a one-line summary with Edit and Reset), then the report feed, which fills the rest and scrolls on its own. The start view is shifted right by half the panel so the world's centre is in the visible part. Scale strip 320px bottom-right. Zoom control top-right.
- Sources are not a tab: the header's health pill ("17/20", red dot when a source failed) opens them in a popover over the panel.
- Phone (≤640px): the panel is a bottom sheet at three heights, changed by the chevron or a swipe on its header: peek (the start: header, feed title and the newest report), half (60vh: filters and feed) and full (Edit layers). The map's bottom controls follow the sheet's top. The scale strip sits at the top and steps aside while a popup is open.
- Map numbers: only the 10 busiest areas in view (not under the panel) carry a count bubble; the rest are 12px rings with the count on hover. Bubbles never compete with place labels.
- Panel rhythm: 14px insets, 8px inside groups, 14px between sections.

### Pages
- `/` landing (Persuade): the live world heat map is the fixed ground of the page, dimmed, with a dark scrim under the copy. First viewport: headline, one sentence, the country search as the primary action, a live count, and the four evidence marks as the scroll cue. Scrolling through four steps (one screen each, a card in panel material) shows official reports alone, then adds headlines, coded news and posts; the active step's mark scales up. Ends on "Start with a place" with Pick a country / Open the live map.
- `/countries.html` (Operate): the map page's panel and scale over a map of country shapes filled in the six bands by reports in the last 7 days (log scale, fire hotspots out). Panel: search, then the 15 busiest as rows (rank, band swatch, name, count); hovering a row outlines its country in signal cyan. Selecting any country opens the map framed on it.
- `/map.html?country=XX`: the country's border drawn as a dashed signal-cyan outline, framed clear of the panel, and a place line at the top of the filters (name · Change · Whole world).
- Buttons (`.btn`): 44px, 8px radius; primary is signal cyan with ground text, the rest raised with a hairline.

## Elevation & Depth

Two levels, both soft and offset: the panel (`0 16px 40px rgba(0,0,0,.5)`) and floating controls and popups (`0 12px 30px rgba(0,0,0,.45)`). No glass blur: the panel is near-opaque so the map never shows through the text.

## Shapes

Small radii throughout: 6px controls, 8px groups and buttons, 12px floating surfaces and popups, pill for the Live chip, the health pill and the topic and evidence chips. Dots are circles with a 2px ground-coloured ring so they separate from the heat.

## Components

### Buttons
- Segmented range control: sunken track, selected segment raised with an inset hairline.
- Icon buttons: 32px (40px on phones), raised fill, hairline border, authored SVG icons only.

### Chips
- `Live` chip: mint, pill-shaped. It pulses once only when a refresh brings new reports, and turns grey with "Paused" while a popup is open.
- Topic chips: one per topic, a toggle button (`aria-pressed` true, mixed or false). On is raised; partly on shows a half dot; off dims the dot and drops the count. A click turns the whole topic on, or off when it is already all on.
- Evidence chips: one per evidence level, its shape in front, `aria-pressed` true or false. The count is what that level holds for the topics that are on. On phones each chip row is one line that scrolls sideways.
- Tags: `New` (lime fill) for reports since the last live refresh. `Approx. place` (outline) for reports located from a city name rather than coordinates. Sentence case, 12px sans.

### Inputs / Fields
- Date inputs on the sunken step, mono numerals, dark colour scheme.

### Navigation
- No tabs. Filters stay visible above the feed, so the feed never hides what produced it.
- View menu (native select): All reports, Disasters in the last 24 h, Official sources only, Conflict and unrest. Any change by hand shows "Custom"; Reset returns to All reports.
- "Edit" / "Done" opens the grid in place of the feed: one row per topic (a fold) and per type, one 40px column per evidence level headed by its shape, counts in every cell, cells outside the filter in muted text. Each type row has a checkbox and an "Only" action (on hover or focus, always on touch screens).
- The summary line names what is on in words: "7 days · conflict, unrest only · coded news, posts off".

### Density scale (signature)
- Six band swatches with "Fewer / Relative density, log scale / More" beneath, plus the zoom hint. It states only relative density, never counts per band.

## Do's and Don'ts

### Do:
- Build any new density view from the six band tokens with hard stops.
- Label inferred or machine-coded data where it is shown (`Place by name`, the source name).
- Use tabular monospace for every number that can change.

### Don't:
- Don't animate anything continuously. Motion marks new information once, then stops.
- Don't use band colours for categories or for decoration.
- Don't put glass blur behind text over the map.
