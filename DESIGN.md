---
name: Event Heat Map
description: Live map of hazards, conflict, unrest, crime, headlines and social posts in the Philippines, read as a nautical chart at night.
colors:
  ground: "#071a21"
  chart: "#061419"
  panel: "#0c2129"
  raised: "#123039"
  ink: "#e6eee9"
  ink-2: "#b2c5c1"
  ink-3: "#7f9a97"
  rule: "#1c3a44"
  rule-2: "#2a5260"
  chosen: "#e6eee9"
  on-chosen: "#071a21"
  chart-magenta: "#e9559f"
  amber: "#f2a33a"
  ok: "#4fd39a"
  danger: "#ff5f6d"
  band-1-deep: "#123c4a"
  band-2-channel: "#1f6f7a"
  band-3-shoal: "#3fa79b"
  band-4-shallows: "#9fd8b0"
  band-5-sand: "#f0e6a8"
  band-6-foam: "#fffaf0"
  topic-disaster: "#f08a3c"
  topic-conflict: "#ef5a7a"
  topic-unrest: "#b49cff"
  topic-crime: "#5cc3ff"
  topic-news: "#9fb2b0"
  topic-health: "#4fd39a"
  topic-politics: "#ff8f7a"
  topic-mobility: "#e5e0cf"
typography:
  display:
    fontFamily: "Atkinson Next, Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(40px, 5vw, 72px)"
    fontWeight: 700
    lineHeight: 1.02
    letterSpacing: "-0.025em"
  section:
    fontFamily: "Atkinson Next, Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(32px, 3.6vw, 52px)"
    fontWeight: 700
    lineHeight: 1.05
    letterSpacing: "-0.02em"
  place:
    fontFamily: "Atkinson Next, Segoe UI, system-ui, sans-serif"
    fontSize: "28px"
    fontWeight: 700
    lineHeight: 1.15
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Atkinson Next, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.35
  body:
    fontFamily: "Atkinson Next, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  dateline:
    fontFamily: "Atkinson Next, Segoe UI, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 700
    letterSpacing: "0.05em"
  sounding:
    fontFamily: "Atkinson Mono, ui-monospace, Cascadia Mono, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
    fontFeature: "'tnum'"
rounded:
  ctl: "6px"
  card: "6px"
  sheet: "10px"
  pill: "999px"
spacing:
  cell: "8px"
  gap: "16px"
  edge: "20px"
components:
  button-primary:
    backgroundColor: "{colors.chosen}"
    textColor: "{colors.on-chosen}"
    rounded: "{rounded.ctl}"
    padding: "0 16px"
    height: "40px"
  button-primary-hover:
    backgroundColor: "#ffffff"
  button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.ctl}"
    padding: "0 16px"
    height: "40px"
  button-hover:
    backgroundColor: "{colors.raised}"
  masthead:
    backgroundColor: "{colors.chart}"
    textColor: "{colors.ink}"
    height: "52px"
    padding: "0 20px"
  seg-button-pressed:
    backgroundColor: "{colors.chosen}"
    textColor: "{colors.on-chosen}"
    height: "32px"
  gchip:
    textColor: "{colors.ink-3}"
    rounded: "{rounded.ctl}"
    padding: "0 8px"
    height: "32px"
  gchip-hover:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.ink}"
  report:
    textColor: "{colors.ink}"
    padding: "14px 20px"
  report-hover:
    backgroundColor: "{colors.raised}"
  title-block:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "16px 18px"
    width: "340px"
  tag-new:
    textColor: "{colors.chart-magenta}"
    rounded: "4px"
    padding: "0 6px"
  panel:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sheet}"
    padding: "16px"
---

# Design System: Event Heat Map, Night Chart

## Overview

**Creative North Star: "The Philippines, read as a nautical chart at night"**

The live map is a chart on a navigator's table. A deep-water ground carries chart-white ink at three strengths, hairline rules and no ornament. The map sits inside a graduated neatline: alternating degree bars along each edge, degrees and minutes beside them, and a magenta tick and coordinate fix that follow the pointer. A title block in the chart's corner names the place in view and its conditions, the way a chart names its sheet. Counts, times and coordinates are soundings, set in a monospace face.

One colour speaks. Chart magenta is the overprint a chart uses for its notices: it marks what just arrived and the place under the pointer, and nothing else. The chosen control is chart white with deep-water text. Everything else that carries colour is data: six depth tints for density, from deep water to foam, and eight topic hues. The screens keep the familiar working layout (top bar, filter rail, map, a tabbed panel); the world lives in type, the neatline, the title block and how colour is spent.

This replaced the "Barangay Tarp" world. Its loud process yellow on navy and its extra-condensed black caps are gone and stay gone.

**Key Characteristics:**
- Deep petrol ground, chart-white ink at three levels, 1 px hairlines, 6 px corners.
- Atkinson Hyperlegible Next for reading, Atkinson Hyperlegible Mono for soundings.
- One accent, chart magenta, reserved for the new and the pointed-at.
- The neatline and title block frame the map; the map owns the field.
- Motion answers live data or the user. Nothing loops at rest except loading.

## Colors

A deep-water chart with chart-white ink, one magenta overprint, and depth tints for data.

### Primary
- **Chart White** (`chosen`): the chosen control. Pressed time-range segment, the primary button, an expanded tool, the selected tab's underline, today's bar in the week, the focus ring. Text on it is Deep Water (`on-chosen`). The primary button lifts to pure white on hover.

### Secondary
- **Chart Magenta** (`chart-magenta`): the overprint. A report that just arrived (a magenta wash that fades over 2.4 s, the "New" tag, the ripple on its place, the Live dot's one pulse), the place under the pointer (the lamp's ring and wash, the neatline ticks and coordinate fix, the hover edge on a report row, the place count in the title block, a hovered count bubble), the loading line, link-hover underlines, the mark's centre and text selection.

### Tertiary
- **Warning Amber** (`amber`): Rising status, a source that is running.
- **Healthy Green** (`ok`): Steady status, healthy sources, the Live dot at rest.
- **Alarm Red** (`danger`): Surging status, failed sources and errors, always with words.

### Neutral
- **Deep Water** (`ground`): page ground, the title block and legend.
- **Chart** (`chart`): the map's own ground, the masthead, inputs and command boxes.
- **Panel** (`panel`) and **Raised** (`raised`): the rail, the right panel, landing ladders and steps; hover and the selected row.
- **Chart White** (`ink`), **Ink 2** (`ink-2`), **Ink 3** (`ink-3`): text at three levels (about 15:1, 10:1 and 5.4:1 on a panel).
- **Rule** (`rule`) and **Rule 2** (`rule-2`): hairlines and control outlines.

### Data
- **Depth tints**, dim to bright: Deep, Channel, Shoal, Shallows, Sand, Foam (`band-1` to `band-6`). Six hard stops, brighter means more, in the same order in the heat, the legend, the status week and the landing chart.
- **Topics**: disaster, conflict, unrest, crime, news, health, politics, mobility (`topic-*`), each tuned to read on deep water.

### Named Rules
**The Overprint Rule.** Magenta marks only what just arrived and the place under the pointer. If it is on screen at rest, away from a pointer or a fresh report, it is a bug. It is never a topic colour.

**The Chosen White Rule.** A chosen control is chart white with deep-water text. There is no second accent for selection.

**The Depth Tint Rule.** Density is six hard bands, never a smooth gradient, in the same order everywhere.

**The One Mark Rule.** A topic has one colour; an evidence level has one shape (solid official, ring headline, dashed ring coded news, small ring post), at every size. Colour never encodes evidence.

## Typography

**Reading face:** Atkinson Hyperlegible Next, variable (weight 200 to 800), self-hosted, Latin and Latin Extended, with Segoe UI and system-ui as fallbacks.
**Sounding face:** Atkinson Hyperlegible Mono, same weights and ranges, with ui-monospace and Consolas as fallbacks.

**Character:** a face built to be read at a glance under poor conditions, set in sentence case and tightened slightly at display sizes. The mono carries every number a navigator would read off the chart: counts, clock times, coordinates, the hour guide.

### Hierarchy
- **Display** (700, clamp 40 to 72 px, 1.02, −.025em): the landing h1, in Ink 2 with the promise (`.hit`) in chart white.
- **Section** (700, clamp 32 to 52 px, 1.05, −.02em): landing section heads and the close.
- **Place** (700, 28 px, 1.15, −.01em; 17 px on phones): the place named in the title block.
- **Title** (600, 15 px, 1.35, three lines at most): report headlines; landing step and Nationwide heads run 17 to 20 px at 1.3.
- **Body** (400, 14 px, 1.5): controls and reading text; the landing lede runs 16 to 19 px at 1.55.
- **Dateline** (700, 12 px, .05em, uppercase): the place and type line above a report, and rail axis labels at .06em.
- **Sounding** (mono, 11 to 13 px, tabular figures): counts, times, coordinates, badges, the guide words; 18 px for the title block's counts.

### Named Rules
**The Sounding Rule.** Every count, time and coordinate is set in the mono face (the `.num` class or `--mono`). Words never are.

**The Sentence Case Rule.** Headlines, places and buttons are sentence case. Uppercase is kept for the 12 px dateline and rail labels only.

## Layout

Everything sits on an 8 px cell; floating panels keep a 16 px gap from the chart's edge.
- **Map page:** a 52 px masthead, then a grid of rail (248 px; View first, then What happened, How we know, Roads), chart (fluid) and panel (392 px). The chart column stacks three rows: the title block docked as a strip across its head, the map inset by a 20 px neatline on all four sides, and the legend with the heat-strength slider docked as a strip at its foot. Nothing but the zoom control, popups and the type grid floats over the map; the title strip keeps two lines, so hovering a report never resizes the chart.
- **Panel:** three tabs, Reports, Status and Nationwide (Nationwide appears only when national news exists). Under the tabs, sticky guide words give the first and last times in view and "1–5 of N", the way a dictionary heads its page.
- **At 1280 px and below:** rail 208 px with ellipsised names, panel 360 px; the legend drops its hint.
- **At 1080 px and below:** the rail collapses to a 72 px strip of marks and counts (names stay as tooltips and in the accessible name); the panel is 320 px; the neatline narrows to 10 px and drops its degree labels, keeping bars and ticks.
- **Phones (640 px and below):** the chart fills the screen inside a 6 px hairline frame; the rail is one sideways strip docked under the bar; the title line and the legend's ramp share one row under the strip; the panel is a bottom sheet with peek, half and full stops.
- **Landing:** headline and calls left, the placement ladder right; the Incoming row; the watch log beside a sticky chart and a sticky Nationwide column; three steps to run your own; a close and the footer, 1320 px wide at most. Under 860 px it stacks and the chart sticks to the top above the log.

## Elevation & Depth

Flat and tonal: chart, then ground, then panel, then raised. Only what floats over the map (type grid, popups, popovers, sheets, zoom controls) takes the one shadow; the docked title block and legend sit flat on Deep Water with a hairline. Panels over the map are opaque, so basemap labels never read through them.

### Shadow Vocabulary
- **Lift** (`box-shadow: 0 18px 40px -18px rgba(0, 0, 0, .8), 0 2px 6px rgba(0, 0, 0, .4)`): anything floating over the map.

### Named Rules
**The Opaque Float Rule.** A panel floating over the chart is solid Deep Water or Panel, never translucent.

## Shapes

Gently rounded: 6 px on controls, cards, the title block and legend; 10 px on sheets, popovers and big panels; 4 px on tags and small code chips; round only for dots, evidence marks, the mark, count bubbles, the lamp and ripples. Rules are 1 px hairlines; the selected tab carries a 2 px chart-white underline; the neatline's degree bars are 4 px.

## Components

- **Masthead:** Chart ground with one hairline under it. The wordmark (16 px, 700) sits beside the mark, a chart-white position ring with a magenta fix at its centre; on phones the map page shows the mark alone. Nav links are Ink 3, chart white when current. On the map page a search field (320 px, Deep Water, Rule 2 hairline, 34 px; 40 px on phones) follows the wordmark. The Live chip is green when live, Rule 2 when paused or not live, Alarm Red with "Offline" when the server does not answer.
- **Buttons:** primary is chart white with deep-water text and turns pure white on hover; plain is a Panel with a Rule 2 hairline that rises to Raised on hover; 40 px tall. Pressed nudges 1 px down.
- **Segmented time range:** a Rule 2 outline split by hairlines, 13 px labels in Ink 2; the pressed segment is chart white.
- **Filter chip:** the topic's 16 px symbol in its colour or a 10 px evidence mark, the name, the count in the mono face. Off dims the symbol to 25%; partly on lights half of it. Pointing at a topic dims the other chips to 45% and dims that topic's dots and rows elsewhere: the chosen line burns brightest.
- **Neatline (signature):** four edge strips around the map, alternating 4 px degree bars in Ink 2, degree-and-minute labels in 10.5 px mono, and a 2 px magenta tick on each edge at the pointer with the coordinate fix in magenta on the south edge. Bars and labels re-space on every move and zoom.
- **Title block (signature):** the place in view (Place type), its count in magenta, the status line, then a hairline and the conditions: level in its colour (Surging red, Rising amber, Steady green, Easing Ink 2), the last 24 hours and the daily average in mono, and the week as seven bars at one scale with today in chart white. Pointing at a report swaps in its place.
- **Legend:** the six depth tints as one 8 px strip, "Fewer / More", and one heat-strength slider (accent chart white) that eases or sharpens the whole heat.
- **Live traffic:** road lines over the heat, under the place names: heavy (`--road-heavy`, 5 px), moderate (`--road-moderate`, 3 px), light (`--road-light`, 1.5 px), closed (`--road-closed`, dashed), each on a thin chart-dark edge. Width and dash carry the level as well as colour. The key sits under its switch in the rail.
- **Report:** dateline (place and type in its topic colour), a three-line headline, then the time in mono, the sourcing mark and the source. Hover or focus raises the row, draws a 1 px magenta edge, lights the place on the map, and dims other rows to 70%. A fresh report is overprinted with a magenta wash that fades and carries the "New" tag.
- **Report point:** from zoom 6, a circle holding its topic's symbol (`TOPIC_SHAPE` in chart.js), over the traffic lines and the place names: 16 px wide under zoom 9, 20 px under zoom 12, then 24 px. The circle says how we know: filled official, 2 px ring headline, dashed ring coded, a 1 px ring 4 px smaller for a post. No blend, so roads never show through.
- **Lamp:** on the report's place, a faint magenta wash, a 34 px magenta ring and, where no points are drawn, a 6 px dot; heat, points and bubbles dim to 55% while it is on.
- **Count bubbles:** deep-water discs ringed in Ink 2 with the count in mono; the one under the pointer fills magenta.
- **Zoom bar:** in, out, and the whole country, 36 px each.
- **List end:** a list that holds more than it shows ends with "The newest N of M" and a Show more button.
- **Map:** Esri's dark grey canvas tinted to deep water by a CSS filter, the sea lifted to Chart so it matches the ground outside the neatline, land a step above the sea, place labels at 60% opacity and faded out at the frame so none sits on the neatline; heat is added with the screen blend.
- **Popovers and popups:** Panel, Rule 2 hairline, Lift shadow, 10 px (6 px on popups); they drop in 8 px from above.
- **Landing ladder and log:** the ladder is the day's placement levels with mono counts set beside their names (17 px, Ink 2) and a 2 px share line in Shoal, magenta when lit; the log is hour marks in mono, numbered entries, dateline, headline and tag line.

### Motion

Motion happens when live data arrives or the user acts. `prefers-reduced-motion: reduce` removes every animation and transition, and the ripple is not drawn.
- **Arrival:** a new report's magenta wash fades over 2.4 s; its place ripples once in magenta (1.6 s, two rings); the Live dot pulses once. The rows below slide down to make room (.42 s); a list scrolled down holds the row being read still instead.
- **Dissolve:** new heat fades up as a copy of the old fades out (.42 s, linear). Unchanged heat and unchanged count bubbles are not redrawn; a changed bubble settles in (.3 s) as the old one lifts off (.16 s).
- **Travel:** the chosen mark slides from the old choice to the new (.28 s): the white block in the time range, the underline in the tabs. A tab's panel comes in 16 px from its side.
- **Fix:** the lamp's ring closes on the place (.35 s). On a flight to a report the heat steps out until the map lands.
- **Plot (landing, the one authored moment):** when the chart is first in view the day's reports are plotted on it, oldest first, each ring closing on its place (1.2 s in all).
- **Sheet (phones):** follows the finger and slides by transform (.32 s).
- **Between pages:** landing and map dissolve into each other (.25 s) with the masthead still, where the browser has view transitions.
- **Rolling counts:** numbers tween to their new value over 600 ms with ease-out.
- **Drop:** popovers, the type grid and the date picker drop in 8 px over .24 s and leave in .15 s; popups rise out of their pin; the place name settles in 4 px on swap; status bars grow over .6 s.
- **Cost:** move by transform and opacity, never by animating height or a canvas filter; nothing animates while hidden; scripted motion goes through `move()` in shared.js, which does nothing under reduced motion.
- **Easing and timing:** one curve, cubic-bezier(.16, 1, .3, 1); hover and state changes .15 s.
- **Loading only:** a thin magenta line slides along the bar's foot while a view loads; a running source dot breathes. Both stop when the work does.

## Do's and Don'ts

### Do:
- **Do** keep magenta for what just arrived and the place under the pointer.
- **Do** make the chosen control chart white with deep-water text.
- **Do** set every count, time and coordinate in the mono face.
- **Do** keep the neatline at every width, even if only as a hairline frame.
- **Do** keep panels over the map opaque, with the one Lift shadow.
- **Do** name every report's source and how it was placed; strip markdown from feed titles before showing them.
- **Do** honour `prefers-reduced-motion`.

### Don't:
- **Don't** bring back process yellow on navy or extra-condensed black caps.
- **Don't** use magenta as a topic or decoration colour.
- **Don't** soften the depth tints into a gradient or reorder the six bands.
- **Don't** let colour alone carry a topic, evidence level or status; pair it with a name, a shape or words.
- **Don't** add any motion that runs without new data or a user action.
