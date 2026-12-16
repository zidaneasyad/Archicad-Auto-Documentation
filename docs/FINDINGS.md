# Findings from live runs

Clean runs on the selection in `test.pln`, 2026-12-16: no samples, no saved settings or label texts, read only.

| Run | Piece | Parts | Size (mm) | Read + arranged | Overlaps reported |
|---|---|---|---|---|---|
| 1 | Minibar cabinet, `N3DR-ENG-G02` | 45 (2 Openings have no body) | 775 x 525 x 918 | 5-7 s | 0 |
| 2 | Wardrobe, `N3DR-MSQM-G00` | 45 | 2489 x 580 x 2900 | 4 s | 0 |
| 3 | Cantilever armchair, `SHELL - 122`, `SHELL - 125` | 3 Shells | 600 x 683 x 1020 | 2 s | 0 |

**Worked on all three at once:** reading a live selection, finding the front, sizes, scale, styles, surroundings, exact radii.

All 17 findings are fixed in the rules, not per piece. Checked with `scripts/check_engine.py` on six saved pieces: 504
drawings (elevations, cut plans, sections, details; 1:5-1:20; text 2.0 and 3.5 mm), 0 overlaps, 0 wrong positions. The
check itself is stricter than before: it now also tests dots, arrows and slashes. Not tested yet: drawing in Archicad.

## Fixed after run 3
| # | Seen | Rule now |
|---|---|---|
| 1 | Shelves, armrest without heights | A unit beside others gets its own height chain, standing inside it. Outline edges count from 10 % of the width, added up over both sides (T2, T13) |
| 2 | One unit, two widths (440 and 471) | One value per edge in every view; bends count towards the edge they end in (T14) |
| 3, 4 | Dot on an arrow, number on a slash | Dots, arrows and slashes are avoided when placing, and are in the check (T3) |
| 5 | Radius shorter than its arrow | At least 2 mm on paper, otherwise in the notes (T9) |
| 6 | Plan shows only the closed top | The plan is cut through the body (T18), at a height that can be changed in the window. Empty = seen from above |
| 7 | No section through the shelf unit | One suggested section per unit, at most two extra |
| 8 | Pole dimensioned to its edge | Slim round parts: to the centre line, drawn only where the part is visible (T15) |
| 9 | Long leader across everything | A label may stand on free space right beside its part (T6) |
| 10 | No mark at the bottom | Height mark at the bottom when it is not at zero |
| 11 | Stray line bits | Bits with a loose end and slivers thinner than one grid cell are dropped; pieces of a real curve join exactly at their ends and stay |
| 12 | Parts add up to 1 mm more or less | Choice in the window: round to 1, 0.5 or 0.1 mm. A note says when the sum still differs |
| 13 | 5 mm gaps have no room | **+ Detail**: draw a box on a drawing, get that part enlarged with its own sizes |
| 14 | 371 in one section, 370 in the other | Largest flat face, else the exact top of the arc, else the longest edge (T14) |
| 15 | No angles | Long sloping edges get their angle to the upright or the level; at most four per view (T16) |
| 16 | Side view with only overall sizes | Wide bends count as positions; a view with nothing but overall sizes may repeat a chain (T7) |
| 17 | Opening without height, not in the notes | Nearly level counts as level (under 1 %). Corners on a leaning face are named in the notes |

## Fixed after run 1
| Seen | Cause | Fix |
|---|---|---|
| A sloped part was labelled "TBC" | Complex profile: the material is inside the profile | `read.py` asks `GetProfiles` |
| Section A's markers covered the Left and Right arrows | The cut was exactly in the middle | The arrows step aside; confirmed again in run 2 |
