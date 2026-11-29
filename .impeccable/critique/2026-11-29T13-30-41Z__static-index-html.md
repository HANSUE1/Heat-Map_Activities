---
target: UI/UX redesign proposal
total_score: 24
max_score: 40
na_heuristics: 
p0_count: 0
p1_count: 3
target_identity: "file:C:\\Users\\Hans\\Documents\\PROGRAMS\\Heatmap\\Heat-Map_Activities\\static\\index.html"
target_fingerprint: "sha256:d3ba5f65ddab1bea65abad9405529d2c153dfb4ea7400aa3494affdcd123e281"
target_path: "C:\\Users\\Hans\\Documents\\PROGRAMS\\Heatmap\\Heat-Map_Activities\\static\\index.html"
timestamp: 2026-11-29T13-30-41Z
slug: static-index-html
---
Method: dual-agent (A: design review · B: detector). Score 24/40.

| # | Heuristic | Score | Key issue |
|---|---|---|---|
| 1 | Visibility of status | 3 | Collapsed phone sheet shows no loading/result cue |
| 2 | Match real world | 3 | "Zoom to level 6" jargon (app.js:286) |
| 3 | User control | 2 | No reset filters; no back after flyTo zoom>=10 (app.js:218) |
| 4 | Consistency | 3 | .cat used for layer row and popup chip; 32/33 vs 16/20 badges look alike |
| 5 | Error prevention | 2 | All/None inside <summary> beside fold toggle |
| 6 | Recognition vs recall | 2 | Reports tab hides active filters |
| 7 | Flexibility | 2 | No search, shortcuts, saved/URL state, sort |
| 8 | Minimalist | 3 | Bubbles double-encode density, cover place labels |
| 9 | Error recovery | 2 | No retry; raw source error strings |
| 10 | Help | 2 | Bubbles and New tag unexplained |

Specificity: authored core (6 hard bands, scale strip, provenance chips); generic chrome (3-tab dark sidebar, stock cluster bubbles).
Detector: 11 findings. Real: 11px text app.css:176 and :31; .cat.empty contrast 4.0:1 app.css:131; radius 14px app.css:183, 10px app.css:173. False positive: 5 text-occlusion (markers under panel), .seg cramped-padding.

Priority issues:
1. [P1] Core task split across tabs; filters invisible from Reports. Fix: feed as main panel content + active-filter summary chips + Reset. (/impeccable layout)
2. [P1] ~80 count bubbles at world zoom cover country labels, duplicate heat. Fix: label top 8-12 clusters only, rest on hover/focus, smaller translucent bubbles. (/impeccable distill)
3. [P1] Phone sheet collapsed shows nothing useful. Fix: 3-snap sheet (peek count+loading+top report / half / full). (/impeccable adapt)
4. [P2] Report select forces zoom>=10, no back, live refresh re-ranks list. Fix: pan-only when visible, Back chip, freeze order while selected, "N new" pill. (/impeccable harden)
5. [P2] 33 layer rows, All/None mis-tap trap. Fix: tri-state group chips with counts, Edit expands, per-row Only, All/None in menu. (/impeccable layout)

Persona red flags: analyst (silent re-rank every 60s, no unread count, no saved view); phone first-timer (closed sheet, chevron only, 33 checkboxes, zoom-level jargon); keyboard (33 checkboxes before feed, popup focus not managed, no skip link).

Minor: initial view ignores 360px panel (Americas covered); .cat rule (app.css:128) leaks into .chip.cat popup chip; duplicate .pop-detail (app.css:54/56); token names differ from DESIGN.md; future-dated rss-inquirer rows from pre-fix data.

Questions: should feed be default view? Is one density encoding enough? Should "what changed since I looked" be the primary view?
