---
name: Event Heat Map
description: Live world map of hazards, conflict, unrest, crime, headlines and social posts, printed as a two-ink risograph atlas.
colors:
  stock: "#eceaf3"
  paper: "#ffffff"
  tint: "#f3f1f8"
  ink: "#1b2160"
  ink-2: "#3c4378"
  ink-3: "#5f6590"
  rule: "#e1deeb"
  rule-strong: "#b9b5cc"
  pink: "#ff4fa3"
  pink-ink: "#c2186f"
  yellow: "#ffd23f"
  ok: "#1d7a45"
  danger: "#b42318"
  band-1-yellow: "#ffe36e"
  band-2-marigold: "#ffb02e"
  band-3-orange: "#ff7034"
  band-4-pink: "#f2399a"
  band-5-violet: "#8b33b8"
  band-6-blue: "#1b2160"
  topic-hazards: "#9a5b00"
  topic-conflict: "#5a3ec8"
  topic-unrest: "#00767c"
  topic-crime: "#b42318"
  topic-news: "#55607a"
typography:
  display:
    fontFamily: "Bricolage Grotesque (self-hosted, variable wght 200-800, opsz 12-96), Segoe UI, system-ui, sans-serif"
    fontSize: "clamp(44px, 6.2vw, 84px)"
    fontWeight: 750
    lineHeight: 0.96
    letterSpacing: "-0.04em"
  section:
    fontFamily: "Bricolage Grotesque"
    fontSize: "clamp(36px, 4.6vw, 64px)"
    fontWeight: 750
    letterSpacing: "-0.035em"
  sheet-title:
    fontFamily: "Bricolage Grotesque"
    fontSize: "28px"
    fontWeight: 750
    letterSpacing: "-0.03em"
  slug:
    fontFamily: "Bricolage Grotesque"
    fontSize: "15px"
    fontWeight: 700
    fontVariantCaps: "all-small-caps"
    letterSpacing: "0.03em"
  headline:
    fontFamily: "Bricolage Grotesque"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.35
  body:
    fontFamily: "Bricolage Grotesque"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  meta:
    fontFamily: "Bricolage Grotesque"
    fontSize: "12px"
    fontWeight: 400
rounded:
  sheet: "20px"
  card: "14px"
  pill: "999px"
components:
  masthead:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    height: "60px"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.pill}"
  button-hot:
    backgroundColor: "{colors.pink}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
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
    border: "1.5px solid {colors.rule-strong}"
  selected:
    backgroundColor: "{colors.pink}"
    textColor: "{colors.ink}"
  tag-new:
    backgroundColor: "{colors.pink}"
    textColor: "{colors.ink}"
---

# Design System: Event Heat Map, the riso atlas

## Overview

The product is printed like a two-ink risograph atlas: credible enough for reference work, with the character of something made by hand. Readers are analysts, journalists, NGO and security staff on long desk sessions in daylight, and responders on phones outdoors, so the ground stays light.

Three rules carry the world:
- **Two inks.** Deep blue carries type, actions and the masthead band. Fluorescent pink marks where you are, what is chosen, and what is live or new. A spot yellow appears only in the mark and on the ticker.
- **Inks overprint.** Where colour is printed over something, it multiplies (`mix-blend-mode: multiply`): the pink stripe under the headline's last words, the mark's two discs, and the heat and country shading printed over the map. This is the only decorative effect.
- **Selection is pink.** The current page, the chosen time range, the chosen sourcing level, the hovered country row and open tools are printed in pink with blue type. Topic and sourcing toggles that are on are solid blue, because many are on at once and pink would shout.

Replaced the wire desk (black-and-white newsprint) and, before it, the dark floating-panel world (November 2026).

## Colors

- **Grounds:** `stock` (lavender grey) behind pages, `paper` (white) for every sheet, `tint` for hover and the meta band inside the reports sheet.
- **Blue ink:** `ink` type and the masthead, `ink-2` secondary copy, `ink-3` muted labels (5.4:1 on paper). `rule` hairlines, `rule-strong` outlines of inactive controls. On the blue band, muted text is `#cfd4ff`, a tint of the band, never grey.
- **Pink ink:** `pink` as a fill only (blue type on it, 4.7:1). `pink-ink` where pink must be text on paper. Link underlines are pink.
- **Band ramp** (`band-1-yellow` to `band-6-blue`): the inks and their overprints, the only colours that mean density. Darker is more, in colour and in greyscale. Six hard stops for the heat, the legend and the country shading.
- **Topics** (`topic-*`): one colour per topic, at least 4.5:1 on paper. On the blue ticker, the type is set in spot yellow instead.
- **Status:** `ok` for healthy sources, `danger` for failures and deaths.

### Named rules
- **The Band Rule:** density is never a smooth gradient. Six bands, hard edges, same order everywhere.
- **The One Mark Rule:** a topic has one colour and an evidence level one shape (solid official, ring headline, dashed ring coded news, small ring post), at every size. Colour never encodes evidence.
- **The Overprint Rule:** decoration is ink printed over ink. No gradients for effect, no glass, no hard offset shadows.

## Typography

Bricolage Grotesque (SIL OFL 1.1), self-hosted from `static/fonts/` as one variable file (weight 200 to 800, optical size 12 to 96, width pinned to normal), Latin subset. Optical sizing is automatic, so display sizes get the sharper cut. Figures are tabular wherever numbers line up.

- Display 750, tracking -0.04em, leading 0.96. Section heads 750.
- Sheet titles 28px / 750 with a pink count badge. Slugs (place and type) 15px / 700 in all small caps. Headlines 15px / 600.
- Labels are sentence case at 13px / 700 in `ink-3`; nothing is set in tracked capitals.
- Nothing below 12px.

## Layout

- **Masthead (every page):** a 60px blue band: the mark and wordmark, nav pills (current page in pink), then page tools. Map page: country search (a pale wash of the band until focused), time segments (24h, 7d, 30d, All, Dates; chosen in pink), Live in pink, Sources.
- **Map page:** the map fills everything under the masthead. Three white sheets float on it with a 14px gap: filters top left (Topics and Sourcing rows of pill toggles), reports on the right (400px, 360px under 1180px), legend bottom left. Zoom and attribution sit just left of the reports sheet. Edit opens the type-by-sourcing grid as a sheet beside the reports. Popups open after the map lands and clear the floating sheets.
- **A report:** PLACE · TYPE in small caps (type in its topic colour, New tag in pink first), the headline, then time in UTC with "Z" and relative time, the evidence mark with its sourcing level and outlet, and tags. Items are ruled apart; hover tints the row and underlines the headline in pink.
- **Countries page:** the same layout; the right sheet holds the search and a ranked list (rank, swatch, name, count; rows print in pink on hover and outline the country in blue). The map is shaded in the six bands with thin blue borders, printed over the map.
- **Landing:** the claim set large with "how sure we are." overprinted on a pink stripe; below it the lede and live count beside a search card laid slightly askew. Then a full-bleed blue ticker of the newest real reports, with a pause button and hover/focus pause. Then "How we know": a large map in the world's own proportions, with the five sourcing levels as one connected strip of toggles overlapping its foot. Then a blue closing block with Pick a country (pink) and Open the live map.
- **Phones:** masthead wraps to search and time rows; page nav hides. The filter sheet becomes one sideways-scrolling row; the reports sheet is a bottom sheet at peek, half and full; the legend sits under the filters.

## Shapes and depth

Pills for every control, 14px corners on cards and popups, 20px on sheets, 28px on the landing's large blocks. Depth only where something floats: one soft shadow tinted with the blue ink (`--lift`). Everything set into the page is flat.

## Motion

One authored moment: the ticker, running right to left at a reading pace, stoppable with its button, by hover or by focus, and still (scrollable) under reduced motion. Elsewhere only quick colour transitions and the Live pulse when new reports arrive.

## Do's and Don'ts

- Do print selection in pink and actions in blue.
- Do let colour that means data come only from the bands and topics.
- Don't set pink text on paper; use `pink-ink`, or set blue type on a pink fill.
- Don't add a second decorative effect beside the overprint.
- Don't present machine-coded or keyword-matched reports as verified: their sourcing is always named on the line.
