---
name: Event Heat Map
description: Live map of hazards, conflict, unrest, crime, headlines and social posts in the Philippines, set like a barangay tarpaulin for the night shift.
colors:
  ground: "#0a1330"
  chart: "#081029"
  panel: "#13204a"
  raised: "#1b2c5e"
  ink: "#f4f1e8"
  ink-2: "#c3cae3"
  ink-3: "#8d97b5"
  rule: "#22336b"
  rule-2: "#33498a"
  lamp: "#ffd21f"
  on-lamp: "#0a1330"
  fresh: "#e5007e"
  amber: "#ff9a1f"
  ok: "#2fd18b"
  danger: "#ff4d5e"
  band-1-night: "#1d2f6f"
  band-2-cobalt: "#2251b8"
  band-3-cyan: "#00a8e8"
  band-4-green: "#8fe08a"
  band-5-yellow: "#ffd21f"
  band-6-tarp-white: "#fff6d8"
  topic-disaster: "#ff9a1f"
  topic-conflict: "#ff3d9a"
  topic-unrest: "#b98cff"
  topic-crime: "#00b8ff"
  topic-news: "#9aa6c8"
  topic-health: "#2fd18b"
  topic-politics: "#ff7a6b"
  topic-mobility: "#e8e3d3"
typography:
  tarp:
    fontFamily: "Archivo, Segoe UI, system-ui, sans-serif"
    fontSize: "56px"
    fontWeight: 900
    lineHeight: 1
    letterSpacing: "0.005em"
    fontVariation: "'wdth' 62"
  display:
    fontFamily: "Archivo, Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(56px, 6.6vw, 96px)"
    fontWeight: 900
    lineHeight: 0.9
    letterSpacing: "0.005em"
    fontVariation: "'wdth' 62"
  headline:
    fontFamily: "Archivo, Segoe UI, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 900
    lineHeight: 1.1
    letterSpacing: "0.01em"
    fontVariation: "'wdth' 62"
  dateline:
    fontFamily: "Archivo, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 800
    letterSpacing: "0.04em"
    fontVariation: "'wdth' 70"
  title:
    fontFamily: "Archivo, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.35
  body:
    fontFamily: "Archivo, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Archivo, Segoe UI, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 700
    letterSpacing: "0.06em"
rounded:
  ctl: "4px"
  card: "4px"
  sheet: "6px"
  pill: "999px"
spacing:
  cell: "8px"
  gap: "16px"
  section: "24px"
components:
  button-primary:
    backgroundColor: "{colors.lamp}"
    textColor: "{colors.on-lamp}"
    rounded: "{rounded.ctl}"
    padding: "0 16px"
    height: "40px"
  button:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.ctl}"
    padding: "0 16px"
    height: "40px"
  button-hover:
    backgroundColor: "{colors.raised}"
  masthead:
    backgroundColor: "{colors.lamp}"
    textColor: "{colors.on-lamp}"
    height: "56px"
    padding: "0 16px"
  seg-button-pressed:
    backgroundColor: "{colors.on-lamp}"
    textColor: "{colors.lamp}"
    height: "32px"
  gchip:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink-3}"
    rounded: "{rounded.ctl}"
    padding: "0 8px"
    height: "32px"
  gchip-on:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
  report:
    backgroundColor: "{colors.ground}"
    textColor: "{colors.ink}"
    padding: "12px 16px 12px 24px"
  report-hover:
    backgroundColor: "{colors.panel}"
  tag-new:
    backgroundColor: "{colors.fresh}"
    textColor: "#ffffff"
    rounded: "{rounded.ctl}"
    padding: "0 6px"
  panel:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sheet}"
    padding: "16px"
---

# Design System: Event Heat Map, Barangay Tarp

## Overview

**Creative North Star: "The barangay tarp, hung for the night shift"**

The product reads like a tarpaulin banner pinned over a night-blue field. A saturated yellow band carries the bar, the chosen control and the headline of whichever place is in view. Places and counts are set in extra-condensed black capitals, the way a tarp announces a name from across a road. Everything that is not announcing is quiet: deep blue panels, hairline rules, normal-width Archivo for reading.

Two colours speak and each means one thing. Process yellow means "this is the current thing" (the bar, focus, the chosen control, the place headline, the lit item). Process magenta means "this just arrived". Data colour lives elsewhere: the six heat bands and the eight topic hues. The working screens keep the category's familiar structure (top bar, filter rail, map, reports column); the world supplies type, colour and motion, not the layout.

**Key Characteristics:**
- One family, Archivo, in two voices: extra-condensed black caps to announce, normal width to read.
- Night-blue ground, tarp-white ink at three levels, hairline rules, 4 px corners.
- Yellow is reserved; magenta is reserved; neither decorates.
- Motion answers live data or the user. Nothing loops at rest.

## Colors

A night-blue field with tarp-white ink, one yellow, one magenta, and a bright process-colour set for data.

### Primary
- **Process Yellow** (#ffd21f): reserved. Masthead band, focus ring, the chosen control (pressed segment, current nav, expanded tool), the sticky place headline's 4 px underline and its count, the lit report or log entry (dot, numeral), today's column, link-hover underline, and the square-top strip on the landing ladder and Nationwide column. Text on yellow is Night Ink (#0a1330, `on-lamp`); on the masthead the primary button inverts to navy on yellow.

### Secondary
- **Arrival Magenta** (#e5007e): means "just arrived" and nothing else: the unrolling new report, the map ripple, the "New" tag, the Live dot and its one-shot pulse, the mark's centre.

### Tertiary
- **Warning Orange** (#ff9a1f): Rising status, running sources, also the disaster topic.
- **Healthy Green** (#2fd18b): Steady status, healthy sources, the health topic.
- **Alarm Red** (#ff4d5e): Surging status, failed sources and errors, always with words.

### Neutral
- **Night Field** (#0a1330): page ground, rail and reports column.
- **Chart Ground** (#081029): the map's own ground, inputs, the landing chart.
- **Panel** (#13204a) and **Raised** (#1b2c5e): floating panels, ladders and steps; hover and the selected row.
- **Tarp White** (#f4f1e8), **Ink 2** (#c3cae3), **Ink 3** (#8d97b5): text at three levels (about 16:1, 10:1, 5.4:1 on a panel).
- **Rule** (#22336b) and **Rule 2** (#33498a): hairlines and control outlines.

### Data
- **Heat bands**, dim to bright: Night Blue #1d2f6f, Cobalt #2251b8, Cyan #00a8e8, Green #8fe08a, Yellow #ffd21f, Tarp White #fff6d8. Six hard stops, brighter is more, same order in the heat, legend and landing chart.
- **Topics**: disaster orange #ff9a1f, conflict pink #ff3d9a, unrest violet #b98cff, crime sky #00b8ff, news slate #9aa6c8, health green #2fd18b, politics coral #ff7a6b, mobility cream #e8e3d3.

### Named Rules
**The Reserved Yellow Rule.** Yellow marks the current thing: bar, focus, chosen, the place headline, the lit item. It is never a topic colour and never decoration. Band 5 and band 6 reuse yellow and tarp white only as the top of the density ramp.

**The Arrival Rule.** Magenta appears only for data that has just arrived. If it is on screen at rest, it is a bug.

**The Band Rule.** Density is six hard bands, never a smooth gradient, in the same order everywhere.

**The One Mark Rule.** A topic has one colour; an evidence level has one shape (solid official, ring headline, dashed ring coded news, small ring post), at every size. Colour never encodes evidence.

## Typography

**Family:** Archivo, variable (weight 100 to 900, width 62 to 125), self-hosted, Latin and Latin Extended, with Segoe UI and system-ui as fallbacks. Times and counts use the same face with tabular figures (no separate mono).

**Character:** a grotesque that can be squeezed into a banner. At 62% width and weight 900 it shouts a place name across a column; at 100% width it reads quietly at 12 to 15 px.

### Hierarchy
- **Tarp** (900, width 62%, uppercase, word-spacing .12em, line-height .92 to 1): the voice for headlines, place names and counts. Set by the `.tarp` utility and repeated explicitly on each element.
- **Place headline** (tarp, 56 px, 40 px on phones): the sticky place in view, one line, clipped.
- **Display** (tarp, clamp 56 to 96 px, 0.9): the landing h1; a `.hit` span turns the promise yellow.
- **Section** (tarp, clamp 44 to 84 px): landing section heads and the close.
- **Headline** (tarp, 20 to 28 px): panel titles, rail axis labels, ladder and Nationwide titles; 24 to 34 px for status level and rung counts; 32 px for status counts.
- **Dateline** (800, width 70%, 15 px, uppercase, .04em): the place and type line above a report.
- **Title** (600, 15 px, 1.35, three lines at most): report headlines.
- **Body** (400, 14 px, 1.5, normal width): controls and reading text; the landing lede 16 to 19 px.
- **Label** (700, 12 px, .06em, uppercase): popover group heads and source group heads.

### Named Rules
**The Tarp Voice Rule.** Headlines, place names and counts are extra-condensed (62%), weight 900, uppercase, word-spacing .12em. Reading text stays at normal width and sentence case. Never mix the two voices in one string.

**The One Family Rule.** No second face. Hierarchy comes from width, weight and size inside Archivo.

## Layout

Everything sits on an 8 px cell. Both pages share a 56 px yellow masthead.
- **Map page:** a grid of rail (288 px), map (fluid) and reports column (400 px). At 1180 px and below: 240 / fluid / 340, masthead wraps. On phones (640 px and below) the map fills the screen, the rail becomes one sideways strip over it, the reports become a bottom sheet with peek, half and full stops, the type grid and sources become bottom sheets, and the legend moves to the top.
- **Reports column:** the place headline block is sticky at the top of the scrolling list, underlined by a 4 px yellow rule; the list scrolls under it. The country status sits above the list, with the per-topic split folded under a "more" disclosure. The Nationwide shelf holds national news that names no place, folded under its count.
- **Landing:** headline and calls left, the placement ladder right; the Incoming row (sideways scroll, newest first); then the watch log (hour marks, numbered entries) beside a sticky chart and a Nationwide column; then three steps to run your own, a close and the footer, 1320 px wide at most. Under 860 px the layout stacks and the chart sticks to the top above the log.

## Elevation & Depth

Flat and tonal: ground, then panel, then raised. Only what floats over the map (legend, type grid, popups, popovers, sheets, zoom controls) takes the one shadow.

### Shadow Vocabulary
- **Lift** (`box-shadow: 0 18px 40px -18px rgba(0, 0, 0, .85), 0 2px 6px rgba(0, 0, 0, .45)`): anything floating over the map.

### Named Rules
**The Cut Strip Rule.** Emphasis is a 4 px yellow edge on a square-topped panel (ladder, Nationwide, the place headline block), not a shadow or glow.

## Shapes

Square-ish: 4 px on controls, tags, badges and cards; 6 px on sheets, popovers and big panels; round only for dots, evidence marks, the mark, count bubbles and ripples. Hairline 1 px rules; 2 px for the segmented range outline; 4 px only for the yellow strip.

## Components

- **Masthead:** yellow band, navy ink, wordmark in tarp caps beside a mark (a navy ring with a magenta centre). Nav links are navy text; the current page inverts to navy on yellow. Controls on the band redraw themselves in navy via local variables.
- **Buttons:** primary is yellow with navy text (hover a lighter yellow); plain is a panel with a Rule 2 hairline that rises a tone on hover; 40 px tall, 52 px on the landing hero. Pressed nudges 1 px down.
- **Segmented time range (`.seg`):** 2 px navy outline on the yellow bar, tarp-caps 16 px labels; the pressed segment inverts to navy with yellow text.
- **Filter chip (`.gchip`):** a 12 px topic swatch or evidence mark, the name, the count in tarp caps. On is a panel row with a yellow count; partly on adds an inset hairline; off dims the swatch to 25%.
- **Place headline (`#place-name`):** the signature. The place in view in 56 px tarp caps; pointing at a report swaps in its place with a downward unroll; the count beneath it is yellow.
- **Report (`.report`):** dateline (place and type in its topic colour), a three-line headline, then time, sourcing mark and source. Hover or focus puts a yellow dot beside the dateline, lights the place on the map, and dims other rows to 70%. A fresh report carries the magenta "New" tag.
- **Lamp (map):** a warm pool of light 280 px wide on the report's place, with a 20 px yellow ring at its centre; heat, dots and bubbles dim to 55% while it is on.
- **Count bubbles:** dark navy discs ringed in Ink 2 with the count in tarp caps; the one under the pointer fills yellow.
- **Status (country report):** level in its colour (Surging red, Rising orange, Steady green, Easing Ink 2), three tarp-cap counts, the week as columns at one scale with today in yellow, topic rows with thin share lines under a "more" disclosure.
- **Popovers and popups:** panel, Rule 2 hairline, Lift shadow, 6 px (4 px on popups); they drop in from above.
- **Landing ladder and log:** the ladder is five placement rungs with live counts and a 2 px share bar; the log entry is a numeral, dateline, headline and tag line, with an approximate placement prefixed "≈".
- **Map:** Esri's dark grey canvas tinted to the night blue by a CSS filter, a graticule, heat and dots added with the screen blend.

### Motion

Motion happens only when live data arrives or the user acts. Nothing loops at rest, and `prefers-reduced-motion: reduce` removes every animation and transition (and rolling counts set instantly).
- **Arrival:** a new report unrolls from the left in magenta (.9 s) then settles; its place ripples once on the map in magenta (1.6 s, two rings); the Live dot pulses once when a refresh brought new reports.
- **Reheat:** a new time range or filter eases the heat layer in from faint and blurred (.7 s).
- **Rolling counts:** numbers tween to their new value over 600 ms with ease-out; instant under reduced motion.
- **Drop:** popovers, the type grid, date picker and popups drop in 8 px over about .22 s. The place headline unrolls down over .32 s on swap. The landing log unrolls in once, staggered 28 ms per entry; share bars grow over .9 s; the status week columns grow over .6 s.
- **Easing and timing:** one curve, cubic-bezier(.16, 1, .3, 1); hover and state changes .15 s.
- **Loading only:** a thin yellow line slides along the bar's foot while a view loads, and a running source dot breathes while it runs. Both stop when the work does.

## Do's and Don'ts

### Do:
- **Do** keep yellow for the current thing: bar, focus, chosen control, place headline, lit item.
- **Do** keep magenta for data that just arrived, and nothing else.
- **Do** set headlines, place names and counts in the tarp voice (62%, 900, uppercase, word-spacing .12em) and reading text at normal width.
- **Do** name every report's source and how it was placed; noisy sources stay labelled as such.
- **Do** keep the 8 px cell, the three tonal layers and the one Lift shadow.
- **Do** honour `prefers-reduced-motion`.

### Don't:
- **Don't** use yellow or magenta as a topic or decoration colour.
- **Don't** add glow, halos or a second display face.
- **Don't** add any motion that runs without new data or a user action.
- **Don't** soften the band ramp into a gradient or reorder the six bands.
- **Don't** let colour alone carry evidence level or status; pair it with a shape or words.
