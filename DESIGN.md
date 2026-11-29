---
name: Event Heat Map
description: Live world map of hazards, conflict, unrest, crime, headlines and social posts, set as a wire desk.
colors:
  newsprint: "#efefec"
  paper: "#ffffff"
  tint: "#f6f6f3"
  ink: "#111111"
  ink-2: "#3a3a3a"
  ink-3: "#686868"
  rule: "#d8d8d2"
  rule-strong: "#a8a8a1"
  flash: "#e2001a"
  ok: "#1d7a45"
  danger: "#c4122f"
  band-1-straw: "#f4cf62"
  band-2-amber: "#f2a23a"
  band-3-orange: "#e66a2c"
  band-4-red: "#cc2f2f"
  band-5-crimson: "#92173f"
  band-6-aubergine: "#47092b"
  topic-hazards: "#9c600b"
  topic-conflict: "#6b3fc4"
  topic-unrest: "#0e7c86"
  topic-crime: "#c2304f"
  topic-news: "#5b6675"
typography:
  display:
    fontFamily: "Schibsted Grotesk (self-hosted, variable 400-900), Helvetica Neue, Arial, sans-serif"
    fontSize: "clamp(42px, 5.6vw, 82px)"
    fontWeight: 850
    lineHeight: 0.98
    letterSpacing: "-0.035em"
  section:
    fontFamily: "Schibsted Grotesk"
    fontSize: "clamp(32px, 3.6vw, 52px)"
    fontWeight: 850
    letterSpacing: "-0.03em"
  wire-title:
    fontFamily: "Schibsted Grotesk"
    fontSize: "22px"
    fontWeight: 850
    letterSpacing: "-0.02em"
  slug:
    fontFamily: "Schibsted Grotesk"
    fontSize: "12px"
    fontWeight: 800
    letterSpacing: "0.07em"
    textTransform: "uppercase"
  headline:
    fontFamily: "Schibsted Grotesk"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.35
  body:
    fontFamily: "Schibsted Grotesk"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  meta:
    fontFamily: "Schibsted Grotesk"
    fontSize: "12px"
    fontWeight: 400
rounded:
  all: "2px"
  dots: "50%"
components:
  masthead:
    backgroundColor: "{colors.paper}"
    borderBottom: "2px solid {colors.ink}"
    height: "58px"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.all}"
  button:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    border: "1.5px solid {colors.ink}"
  toggle-on:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
  toggle-off:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink-3}"
    border: "1px solid {colors.rule-strong}"
  tag-new:
    backgroundColor: "{colors.flash}"
    textColor: "{colors.paper}"
---

# Design System: Event Heat Map, the wire desk

## Overview

The product is set as a news wire desk. Reports move on the wire; the map shows where. Readers are analysts, journalists, NGO and security staff on long desk sessions in daylight, and responders on phones outdoors, so the ground is light.

Three rules carry the world:
- **Black and white chrome.** Every control, rule and label is ink on paper. Colour belongs to the data alone: topic colours, the heat ramp, and the evidence marks drawn in topic colour.
- **Selection is inversion.** What is on, current or chosen becomes a black block with white type: the pressed desk and sourcing toggles, the current page in the nav, the time range, the hovered country row, the chosen sourcing level.
- **One flash red** (`flash`) for live, new and urgent: the Live mark, the New tag, the loading sweep under the masthead, the wordmark dot. It never means data.

Replaced the earlier dark floating-panel world entirely (November 2026).

## Colors

- **Grounds:** `newsprint` behind pages, `paper` for every sheet (masthead, filter bar, wire column, popovers, cards), `tint` for hover and the wire's meta band.
- **Ink:** `ink` type and heavy rules, `ink-2` secondary copy, `ink-3` muted labels (5.6:1 on paper). `rule` hairlines between items, `rule-strong` outlines of inactive controls.
- **Band ramp** (`band-1-straw` to `band-6-aubergine`): the only colours that mean density. Darker is more, on the light map and in greyscale. The heat gradient is built from these six with hard stops; the legend and the country shading use the same six. The heat layer is drawn at 80% so place names stay readable.
- **Topics** (`topic-*`): one colour per topic, at least 4.5:1 on paper so the wire's type slug can be set in it. General news is a slate neutral.
- **Status:** `ok` for healthy sources, `danger` for failures and deaths.

### Named rules
- **The Band Rule:** density is never drawn in a smooth gradient. Six bands, hard edges, same order everywhere.
- **The One Mark Rule:** a topic has one colour and an evidence level one shape (solid official, ring headline, dashed ring coded news, small ring post), identical at every size and place. Colour never encodes evidence.
- **The Ink Rule:** no colour in chrome. A control that needs emphasis inverts.

## Typography

Schibsted Grotesk (SIL OFL 1.1), a newspaper house face, self-hosted from `static/fonts/` as one variable file (weights 400 to 900) with its italic, Latin subset. Figures are tabular wherever numbers line up. No monospace except `code`.

- Display (landing) 850, tight tracking, near-solid leading. Section heads 850.
- Wire title 22px / 850. Slugs: 12px / 800, capitals, 0.07em tracking. Headlines 15px / 600.
- Labels in the filter bar and table heads: 12px / 800 capitals, 0.09em, `ink-3`.
- Nothing below 12px.

## Layout

- **Masthead (every page):** wordmark with the flash dot, page nav (current page inverted), then page tools. Map page: country search, time range (24h, 7d, 30d, All, Dates with a date dropdown), Live, Sources. A 2px ink rule closes it.
- **Map page:** under the masthead, the filter bar: DESKS (topic toggles with counts) and SOURCING (evidence toggles with counts). Below, the wire column (420px, 360px under 1180px) docked left with a 1px ink edge, and the light grey canvas map filling the rest. The wire column: title and count, a tinted meta band (place line with Choose a country / Change / Whole world, the summary sentence, View menu, Edit, Reset, history progress), then the wire items, then the stored-range footer. Edit opens the type-by-sourcing grid as a sheet over the map's top-left corner. Legend bottom-right, zoom top-right.
- **Wire item (the signature move):** DATELINE (place, or the country when the place is an alert's area list) — TYPE in its topic colour; the headline; then time in UTC with "Z" and relative time, the evidence mark with its sourcing level and outlet, and tags (New in flash red, deaths, Approx. place). Items are ruled apart, hover tints and underlines the headline.
- **Countries page:** the same desk layout: the column holds the search and a ruled ranked table (rank, shading swatch, name, count; rows invert on hover and outline the country in ink on the map); the map is shaded in the six bands with white borders.
- **Landing:** two columns: the display headline, lede, country search and live count on the left; "On the wire now" (the six newest real reports, future-dated items left out) on the right. Then "How we know": a ruled table of the four sourcing levels as toggle rows beside a strip map that shows only the chosen level. Then "Start with a place" with Pick a country / Open the live map.
- **Phones:** masthead wraps to search and time rows; page nav hides (the place line links to Countries). The filter bar scrolls sideways. On the map page the wire is a bottom sheet at peek, half and full; the legend moves to the top and steps aside while a popup is open.

## Shapes and depth

Square corners: 2px on every control, sheet and popup. Circles only for dots and count bubbles. Depth only where something floats: dropdowns, the Edit grid, the Sources popover and popups take one soft shadow; everything else is flat and ruled.

## Components

- **Buttons:** 44px (54px in the landing hero), 2px radius. Primary solid ink with white type; secondary outlined in 1.5px ink.
- **Toggles (desks, sourcing):** outlined `rule-strong` when off with muted type and a faded mark; inverted when on; partly on shows a 3px ink underline.
- **Count bubbles:** white discs with a 1.5px ink ring and the count in ink; small muted rings for the rest; hover inverts.
- **Popups:** a white sheet with an ink border: type chip in its topic colour, sourcing chip, details, and "Open the article" as a solid ink button.
- **Sources popover:** grouped by sourcing level, each source with a status dot (`ok`, running ink, `danger`, off).

## Do's and Don'ts

- Do keep chrome black and white; reach for inversion, not colour, to show state.
- Do set every place, type and time on the wire item the same way.
- Don't use flash red for anything but live, new and urgent.
- Don't round corners past 2px or add shadows to things that don't float.
- Don't present machine-coded or keyword-matched reports as verified: their sourcing is always named on the line.
