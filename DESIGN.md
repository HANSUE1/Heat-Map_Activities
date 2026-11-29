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
  group-hazards: "#f0a35e"
  group-crime: "#f07178"
  group-unrest: "#c792ea"
  group-headlines: "#82aaff"
  group-social: "#7fdbca"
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
  tab-selected:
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
The shell is graphite with 1px hairlines and almost no ornament. Colour does three jobs only: the band ramp owns density, five muted group colours own categories, and signal cyan owns focus and selection.
Numbers are measurements, so they are set in tabular monospace and line up in columns.

## Colors

### Primary
- **Band ramp** (`band-1-cobalt` to `band-6-red`): the only colours allowed to mean density. The heat layer gradient is built from these six tokens with hard stops, and the scale strip shows the same six.

### Secondary
- **Group marks** (`group-hazards`, `group-crime`, `group-unrest`, `group-headlines`, `group-social`): one per category group, used as the same dot on the map, in Layers and in Reports.

### Tertiary
- **Signal cyan** (`signal-cyan`): focus rings, the selected tab underline, checkboxes, links and text selection.

### Neutral
- `graphite-ground` is the map and page ground. `panel`, `raised` and `sunken` are the three surface steps. `hairline` and `hairline-strong` are the only rule colours. `muted` is secondary text (about 7:1 on the panel).

### Named Rules
- **The Band Rule:** density is never drawn in a smooth gradient. Six bands, hard edges, same order everywhere.
- **The One Mark Rule:** a category group has one dot, identical at every size and place.

## Typography

System UI sans for all text: the Operate surface reads best in the platform's own face. Monospace only for data: counts, dates, times and code.

### Hierarchy
- Title 15px / 650. Body 14px. Meta and controls 12–13px. Tags 10px mono caps, 0.06em tracking.

## Layout

- Map: Esri satellite imagery, dimmed so the bands read on top, with place labels above the heat. One world only: no repeated copies, panning stops at the edges, and the minimum zoom keeps the world filling the window.
- Desktop: full-bleed map. Floating 360px panel top-left (header, time range, Layers/Reports tabs, footer). Scale strip 320px bottom-right. Zoom control top-right.
- Phone (≤640px): the panel becomes a bottom sheet (max 72vh, collapsed at start), and the scale strip moves to the top, leaving room for the zoom control.
- Panel rhythm: 14px insets, 8px inside groups, 14px between sections.

## Elevation & Depth

Two levels, both soft and offset: the panel (`0 16px 40px rgba(0,0,0,.5)`) and floating controls and popups (`0 12px 30px rgba(0,0,0,.45)`). No glass blur: the panel is near-opaque so the map never shows through the text.

## Shapes

Small radii throughout: 6px controls, 8px groups and buttons, 10–12px floating surfaces, pill only for the Live chip. Dots are circles with a 2px ground-coloured ring so they separate from the heat.

## Components

### Buttons
- Segmented range control: sunken track, selected segment raised with an inset hairline.
- Icon buttons: 32px (40px on phones), raised fill, hairline border, authored SVG icons only.

### Chips
- `Live` chip: mint, pill-shaped. It pulses once only when a refresh brings new reports, and turns grey with "Paused" while a popup is open.
- Tags: `New` (lime fill) for reports since the last live refresh. `Place by name` (outline) for reports located from a city name rather than coordinates.

### Inputs / Fields
- Date inputs on the sunken step, mono numerals, dark colour scheme.

### Navigation
- ARIA tabs (Layers, Reports) with a 2px cyan underline on the selected tab. Arrow keys move between them.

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
