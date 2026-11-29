---
name: Event Heat Map
description: Live world map of hazards, conflict, unrest, crime, headlines and social posts, set as a night console where light means activity.
colors:
  ground: "#04060c"
  panel: "#0a0f1c"
  tint: "#111a2e"
  ink: "#e8eeff"
  ink-2: "#b4bfdc"
  ink-3: "#7f8bb0"
  rule: "#1a2440"
  rule-strong: "#2c3a63"
  led-cyan: "#38e8ff"
  led-green: "#3dff9a"
  led-magenta: "#ff3da8"
  led-amber: "#ffb627"
  danger: "#ff4d5e"
  band-1-indigo: "#2b1e74"
  band-2-violet: "#6a2bd6"
  band-3-magenta: "#c62fc0"
  band-4-coral: "#ff4f7b"
  band-5-amber: "#ffa23a"
  band-6-white-hot: "#fff3b0"
  topic-hazards: "#ffb627"
  topic-conflict: "#b18cff"
  topic-unrest: "#2ee6c8"
  topic-crime: "#ff5a6e"
  topic-news: "#9aa7c7"
typography:
  display:
    fontFamily: "Oxanium (self-hosted, variable 200-800), Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(40px, 5.4vw, 76px)"
    fontWeight: 700
    lineHeight: 1.02
    letterSpacing: "-0.02em"
  section:
    fontFamily: "Oxanium"
    fontSize: "clamp(32px, 4vw, 56px)"
    fontWeight: 700
  label:
    fontFamily: "Oxanium"
    fontSize: "11-13px"
    fontWeight: 700
    letterSpacing: "0.12-0.2em"
    textTransform: "uppercase"
  headline:
    fontFamily: "Oxanium"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.35
  body:
    fontFamily: "Oxanium"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  time:
    fontFamily: "ui-monospace, Cascadia Mono, Menlo, Consolas"
    fontSize: "12px"
rounded:
  panel: "14px"
  card: "10px"
  control: "8px"
components:
  masthead:
    backgroundColor: "rgba(6, 9, 18, .92)"
    borderBottom: "1px {colors.rule}, with a cyan hairline glowing along its foot"
    height: "60px"
  button-primary:
    backgroundColor: "{colors.led-cyan}"
    textColor: "#021018"
    glow: "0 0 22px -6px {colors.led-cyan}"
  button:
    backgroundColor: "{colors.panel}"
    border: "1px solid {colors.rule-strong}"
    hover: "cyan text, cyan border, soft glow"
  selected:
    textColor: "{colors.led-cyan}"
    border: "cyan at 40-45%"
    backgroundColor: "cyan at 7-10%"
  led:
    size: "8px"
    glow: "0 0 6px c, 0 0 16px c at 45%"
---

# Design System: Event Heat Map, the night console

## Overview

The product is a dark instrument: the world at night, where light means something happened. It was set this way on an explicit brief: dark mode throughout, glowing LED-style indicators for data, status and interaction, an intro sequence on the landing, an interactive 3D globe as the dashboard, and a high-energy dive from the globe into each country's report.

Three rules carry the world:
- **Light means something.** Glow is reserved for LEDs (status, live, new, chosen) and for data (heat, hotspots, topic colours). Type and panels never glow for decoration.
- **Brighter is more.** The heat bands run from dim indigo to white-hot. The globe's land dots, the hotspot spikes, the hero's LED world and the map all read the same way.
- **Selection is lit.** What is on, current or chosen turns cyan: a cyan outline and text over a faint cyan wash, or a lit bar along its edge.

Replaced the riso atlas (two-ink print), which replaced the wire desk and the first dark floating-panel world (November 2026).

## Colors

- **Grounds:** `ground` behind everything, `panel` for floating panels (at 86-94% over the map or globe), `tint` for hover.
- **Type:** `ink` for text, `ink-2` secondary, `ink-3` muted (5.3:1 on a panel). `rule` hairlines, `rule-strong` control outlines.
- **LEDs:** `led-cyan` for interaction, selection and the brand mark; `led-green` for live and healthy; `led-magenta` for new and incoming; `led-amber` and `danger` for warnings and failures. An LED is a small dot of its colour with a two-step glow (`--glow`).
- **Band ramp** (`band-1-indigo` to `band-6-white-hot`): the only colours that mean density. Six hard stops for the heat, the legend, the globe's land and the hotspots.
- **Topics** (`topic-*`): one colour per topic, bright enough to read on a panel.

### Named rules
- **The Band Rule:** density is never a smooth gradient. Six bands, hard edges, same order everywhere; brighter is more.
- **The One Mark Rule:** a topic has one colour and an evidence level one shape (solid official, ring headline, dashed ring coded news, small ring post), at every size. Colour never encodes evidence.
- **The Light Rule:** glow only on LEDs and data. Heat and dots on the dark map use the screen blend, so light adds.

## Typography

Oxanium (SIL OFL 1.1), self-hosted from `static/fonts/` as one variable file (weight 200 to 800), Latin subset: squared, instrument-like, legible at 12px. Labels, nav and slugs are letter-spaced capitals. Times are set in the system monospace because they are measurements. Nothing below 11px; labels at 11px are capitals with wide tracking.

## Layout

- **Masthead (every page):** the ring-and-core mark and wordmark in spaced capitals, nav (Globe, Live map; the current page lit cyan with an LED), then page tools. A cyan hairline glows along its foot.
- **Landing (`/`):** the intro (below), then the hero: headline with "how sure we are." lit cyan, lede, Enter the globe and a country search, the live count with a green LED, all over the LED world map that the intro built (a scrim keeps the copy readable). Then the Incoming ticker with a pause button, "How we know" (a large dark map over a strip of five lit sourcing toggles), a closing call and the footer.
- **Globe (`/countries.html`, every country: Natural Earth 1:50m, 237 countries and territories):** it fades in out of deep space: the stars, then the globe rising, then the masthead and instruments. `?focus=XX` (the landing's search) dives into that country once the globe has arrived. the globe centre stage on a deep-space glow with a sparse star field. Land is drawn as LED dots lit in each country's band; borders are faint lines that light cyan and lift under the pointer; the busiest cells rise as light spikes; the six busiest countries pulse with rings. It turns slowly until touched and starts facing the visitor's own longitude. Global status panel on the left (total, topics with LEDs and lit share bars, scale); search and Most active list on the right (pointing at a row turns the globe to it). Phones: status as a strip on top, the list as a bottom sheet, the globe between.
- **Country report (`/map.html?country=XX`, and `/map.html` for the world):** the dark map edge to edge with three panels floating on it: filters top left, reports on the right (place line lit cyan, Back to the globe), legend bottom left. Panel corners are ticked in cyan like a bezel. For a country, the reports panel opens with its **status**: an annunciator level (Surging red, Rising amber, Steady green, Easing cyan, Quiet unlit) comparing today with the week's daily average of reports placed inside the border, three rolling counters (last 7 days, today, daily average), the week as LED-segment columns (today in magenta), and topic rows with LEDs and lit share lines. It names itself "Report activity": it measures reporting, not danger.
- **Phones:** masthead wraps; page nav hides; filters scroll sideways; the reports panel is a bottom sheet at peek, half and full.

## Motion

GSAP (CDN) drives the page transitions, the dive and the counters; the intro is a canvas sequence. Everything collapses to the settled state under reduced motion.

Two authored moments, each skippable or quick, plus small LED behaviour:
- **The intro (landing, about 3 s):** a cyan scan line opens; the land assembles in LEDs row by row out from the middle (from the real borders); the week's hotspots flare; the name decodes from noise, then flies apart as the page fades up in order (masthead, headline, lede, actions, count, ticker). Skip, a click or any key ends it; reduced motion shows the settled frame only; a CSS failsafe shows the page after 7 s if scripts fail.
- **Leaving the landing for the globe:** the page dims, drifts back and blurs (GSAP), and the globe page fades in.
- **The dive (globe to report, about 2.4 s, one GSAP timeline):** the panels fly off, the globe swings to face the country while pulling back, then plunges in; a shock ring bursts from the centre, light rays streak past, the dark closes in around a bright core, the country's name locks on from a blur, and a cyan-white flash hands over to the report, which surfaces out of the glare.
- **Numbers:** totals and status counters roll up like LED counters; day columns and topic lines grow in with a short stagger.
- **LEDs:** Live breathes slowly; a refresh with new reports sends one pulse; running sources breathe; the ticker runs at reading pace and stops on hover, focus or its pause button.

## Shapes and depth

14px corners on panels, 10px on cards and popups, 8px on controls. Panels float with one deep shadow and a faint inner top highlight. Nothing is glass: panels are solid at 86-94%.

## Do's and Don'ts

- Do keep glow for LEDs and data; type stays clean.
- Do keep the globe usable without WebGL: the list and search open every report, and the stage says why it is empty.
- Don't add a third motion moment.
- Don't present machine-coded or keyword-matched reports as verified: their sourcing is always named on the line.
