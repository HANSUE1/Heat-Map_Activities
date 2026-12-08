---
name: Event Heat Map
description: Live map of hazards, conflict, unrest, crime, headlines and social posts in the Philippines, kept like a chart on night watch.
colors:
  ground: "#0d0a09"
  chart: "#120d0b"
  panel: "#17110f"
  raised: "#201714"
  ink: "#e6d9c8"
  ink-2: "#b8a897"
  ink-3: "#948376"
  rule: "#2b211d"
  rule-2: "#3d2f29"
  lamp: "#ff5a3c"
  amber: "#f2a641"
  ok: "#8dbb6c"
  band-1-maroon: "#3a1512"
  band-2-oxblood: "#6e1f16"
  band-3-brick: "#b2341f"
  band-4-ember: "#e0672c"
  band-5-amber: "#f2a641"
  band-6-chart-white: "#f6e3c4"
  topic-hazards: "#f2a641"
  topic-conflict: "#e2748f"
  topic-unrest: "#d3c26a"
  topic-crime: "#c58fd6"
  topic-news: "#a39686"
  topic-health: "#63c7a1"
  topic-politics: "#a49cf0"
  topic-mobility: "#6fa8dc"
typography:
  display:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(40px, 5.2vw, 76px)"
    fontWeight: 800
    lineHeight: 1.02
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 800
    lineHeight: 1.15
    letterSpacing: "-0.015em"
  title:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.35
  body:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "Atkinson Hyperlegible Next, Segoe UI, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 700
    letterSpacing: "0.06em"
  data:
    fontFamily: "Atkinson Hyperlegible Mono, ui-monospace, Cascadia Mono, Menlo, Consolas, monospace"
    fontSize: "12px"
    fontWeight: 400
rounded:
  ctl: "6px"
  card: "8px"
  sheet: "8px"
  pill: "999px"
spacing:
  cell: "8px"
  gap: "16px"
  section: "24px"
components:
  button-primary:
    backgroundColor: "{colors.lamp}"
    textColor: "{colors.ground}"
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
  filter-row:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.ctl}"
    padding: "0 8px"
    height: "32px"
  search-input:
    backgroundColor: "{colors.chart}"
    textColor: "{colors.ink}"
    rounded: "{rounded.ctl}"
    height: "40px"
  panel:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sheet}"
    padding: "16px"
---

# Design System: Event Heat Map, Night Watch

## Overview

**Creative North Star: "The chart kept on night watch"**

The map is a chart read through a long shift in a dim room. The table is warm black, the chart paper is read at night, and one lamp (red, like a chart-room light that spares dark-adapted eyes) lights only what needs the eye: focus, the current page, today, and the place of the report under the pointer. Everything else stays dim. Density is warm light on the chart, brighter where more was reported.

It replaced the night console (neon LED glow and Oxanium, November 2026), which had become the category's dark dashboard with glowing edges. The working screens read as a standard product of their category: a top bar, a filter rail, the chart, a reports column. The world contributes type, palette, density and one move, the lamp; it never supplies the layout or the controls.

**Key Characteristics:**
- One light: the lamp red is the only thing that ever looks lit; nothing glows for decoration.
- Warm black ground, chart-paper ink at three levels, hairline rules, a 15-degree graticule.
- One type family (Atkinson Hyperlegible Next), its Mono for times, counts and coordinates.
- Calm: no intro, no pulses, no marquee. Motion only answers the user or new data.

## Colors

Warm, low-blue and low-luminance: a palette chosen for a dark-adapted eye, with one red light.

### Primary
- **Lamp Red** (#ff5a3c): focus rings, the current page and time range (a 2 px underline), today's day column, the primary button, the "New" tag, the lamp's ring on the map, and on the landing the log entry under the pointer (its numeral, its ring on the chart, its ladder rung and the current hour mark). Also the failed and surging states, always with words.

### Secondary
- **Watch Amber** (#f2a641): warnings and the Rising status; also the hazards topic and the fifth heat band.
- **Lamp-Lit Sage** (#8dbb6c): live and healthy: the Live dot, healthy sources, the Steady status.

### Neutral
- **Table Black** (#0d0a09): the page ground, top bar, rail and reports column.
- **Night Chart** (#120d0b): the map's own ground and input fields.
- **Panel** (#17110f) and **Raised** (#201714): floating panels; hover and the selected row.
- **Chart Ink** (#e6d9c8), **Ink 2** (#b8a897), **Ink 3** (#948376): text at three levels, 13:1, 8:1 and 5:1 on a panel.
- **Rule** (#2b211d) and **Rule 2** (#3d2f29): hairlines and control outlines.

### Data
- **Heat bands**, dim to bright: Maroon #3a1512, Oxblood #6e1f16, Brick #b2341f, Ember #e0672c, Amber #f2a641, Chart White #f6e3c4. Six hard stops, the same in the heat, the legends and the landing chart.
- **Topics**, a low-blue night set: Hazards amber #f2a641, Conflict rose #e2748f, Unrest brass #d3c26a, Crime lilac #c58fd6, News warm grey #a39686. Health teal #63c7a1, Elections violet #a49cf0 and Traffic blue #6fa8dc break the low-blue rule: with eight topics the warm hues ran out.

### Named Rules
**The One Light Rule.** Lamp red is the only light on the page. It marks what needs the eye now and nothing else; no glow, no halo, no second accent.

**The Band Rule.** Density is six hard bands, never a smooth gradient, brighter is more, in the same order everywhere.

**The One Mark Rule.** A topic has one colour and an evidence level one shape (solid official, ring headline, dashed ring coded news, small ring post), at every size. Colour never encodes evidence.

## Typography

**Body and display:** Atkinson Hyperlegible Next (variable 200 to 800, self-hosted, Latin and Latin Extended), with Segoe UI and system-ui as fallbacks.
**Data:** Atkinson Hyperlegible Mono, for times (06:24Z), counts in rails and lists, coordinates and dates.

**Character:** a face drawn for legibility at low acuity: open, unambiguous letterforms that stay readable at 12 px at three in the morning. Hierarchy comes from size and weight inside one family.

### Hierarchy
- **Display** (800, clamp(40px, 5.2vw, 76px), 1.02, -0.03em): the landing headline only.
- **Section** (800, clamp(32px, 4vw, 56px), 1.05, -0.025em): landing section headings.
- **Headline** (800, 22px, 1.15): panel titles (Reports); 18px for the status level.
- **Title** (600, 15px, 1.35): report headlines, three lines at most.
- **Body** (400, 14px, 1.5): controls and running text; the lede at 16 to 19px, 34em wide.
- **Label** (700, 12px, 0.06em, uppercase): rail and list section headings (What happened, How we know, Most active). Never above another heading.
- **Data** (Mono 400, 12px): times, counts, dates.

### Named Rules
**The One Family Rule.** Display, labels and captions are one family; Mono appears only where the text is a measurement.

## Layout

The working pages are a chart table in columns on an 8 px cell: every gap and padding is a multiple of 8.
- **Top bar** (56 px, both pages): mark and name, Live map, then page tools: time range, Live, sources.
- **Map page:** a grid of rail (288 px), chart (fluid) and reports column (400 px). Below 1180 px: 240 / fluid / 340. On phones the chart fills the screen, the rail becomes one sideways strip over it, and the reports become a bottom sheet (peek, half, full).
- **Landing:** headline and calls on the left, a placement ladder on the right (five rungs: exact point, town or city named, province named, outlet's home city, Nationwide; live 24-hour counts in Mono, a 2 px share hairline under each rung). Then the Incoming row, then the watch log (UTC hour marks in Mono, numbered entries) beside a sticky chart of the islands (land in dots, a 5-degree graticule, the day's heat in the six bands, numbered rings) and a Nationwide column. Then Run your own (three steps with copy buttons), a close and the footer, 1320 px wide at most. On phones the chart sticks to the top above the log. The landing does not load Leaflet.

## Elevation & Depth

Flat by default, tonal layers for structure: ground, then panel, then raised. Only what floats over the chart (legend, type editor, popups, phone sheets, the sources popover) takes the one shadow.

### Shadow Vocabulary
- **Lift** (`box-shadow: 0 16px 40px -16px rgba(0, 0, 0, .8), 0 2px 6px rgba(0, 0, 0, .4)`): anything floating over the chart.

## Shapes

Square-ish: 6 px on controls, 8 px on panels, popups and sheets, 4 px on tags and badges, round only for dots, marks and the pill hint. Hairline (1 px) rules; the only thicker line is the 2 px lamp underline on the current page and time range, and the 2 px share hairline under each placement rung on the landing.

## Components

- **Buttons:** primary is the lamp itself (red fill, black text); plain is a panel with a Rule 2 hairline that rises a tone on hover. 40 px tall, 52 px on the landing hero.
- **Filter rows (rail):** a 12 px topic swatch or evidence mark, the full name, the count in Mono. On is a panel row; partly on adds an inset hairline; off dims the swatch.
- **Segmented time range:** hairline-separated buttons; the pressed one is raised with the lamp underline.
- **Report row:** dateline in small caps of the source place, the type in its topic colour, the headline, then the time (Mono), sourcing mark and source. Hover or focus puts a lamp dot beside the dateline, lights the place on the map, and dims every other row to 55%.
- **The lamp (map):** a warm pool of light, 280 px, on the report's place with a 20 px lamp-red ring at its centre, over the heat and under the place names; heat, dots and bubbles dim to 55% while it is on. It follows the pointer on rows and dots and stays on an open popup.
- **Log entry (landing):** a numeral, the dateline, headline and a tag line; an approximate placement is prefixed "≈". Hover or focus lamps its numeral red, rings its place on the chart with the lamp's warm pool, lights its ladder rung, dims every other entry to 55% and every other chart label to 35%.
- **Count bubbles:** dark discs ringed in Ink 2 with the count; the lamp fills the one under the pointer.
- **Status (country report):** level in its colour (Surging lamp red, Rising amber, Steady sage, Easing Ink 2, Quiet unlit), three counts, the week as solid columns at one scale with today in lamp red, topic rows with thin share lines.
- **Chart:** Esri's dark grey canvas warmed and darkened by a CSS filter, the graticule every 30 by 15 degrees, heat and dots added with the screen blend.

## Do's and Don'ts

### Do:
- **Do** keep the lamp for what needs the eye now: focus, current, today, the report under the pointer.
- **Do** name every report's source and how it was placed; noisy sources stay labelled as such.
- **Do** keep counts, times and coordinates in Mono and tabular.
- **Do** keep the 8 px cell and the three tonal layers.

### Don't:
- **Don't** add glow, halos, neon edges or a second accent colour.
- **Don't** add an intro, a pulse, a marquee or any motion that runs without new information.
- **Don't** put a small label above a heading; section labels are the headings.
- **Don't** add blue light: new data colours come from the warm, low-blue set.
