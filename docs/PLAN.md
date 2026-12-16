# Plan: Furniture Auto Documentation

> **2026-12-16:** direction changed to a tool with its own window. Read `APP_PLAN.md` first (proposal); it wins where the two differ.

Written 2026-12-16, revised the same day around the reference sheets (`docs/STYLE.md`) and the MSQM furniture.
**Built and seen live:** two sections of the MSQM minibar in `test.pln`, with dimensions, labels and saved views
(`python scripts/document.py msqm_minibar`). **Not built:** the layout sheet, and choosing cuts and chains automatically.

## Goal
Select one piece of furniture, run the tool, get one A3 sheet a joiner can read. The draughtsman fixes, never redraws.

**Done means**, for each pilot:
1. One or two sections that show how the piece is built are on one A3 sheet, at 1:5 or 1:10, with no overlaps.
2. Overall width, depth and height are dimensioned, and every visible part can be located from the chains.
3. Every dimension value matches the model geometry within 0.5 mm.
4. Functions and main materials are named in the reference's words, or say "TBC".
5. No view has a "Custom" setting.
6. The furniture itself is unchanged.

## Scope
- **In:** one free-standing or built-in piece, made of native elements (Wall, Slab, Column, Beam, Shell, Morph).
- **Later:** whole rooms, several pieces on one sheet, cutting lists, GDL objects, hardware schedules.
- **Out:** correcting the model. Problems are reported, not fixed.

## Drawing set
The reference sheets show **sections only**: one through the depth, one along the front, or two different cuts.
| View | Archicad tool | When |
|---|---|---|
| Section 1, through the depth | Section tool, limited depth | Always |
| Section 2, along the front, through the drawers | Section tool, limited depth | Always |
| Plan, four elevations, 3D view | Floor plan, Elevation, 3D Document | Optional extra, when asked for |
| Details 1:5 | Detail tool, on a section | Where a dimension is too small to read |

**Isolating the piece.** Furniture shares one layer, so a layer combination cannot hide the neighbours. Each elevation
line sits just outside the piece, is as long as the piece, and has a depth limit just behind it. The layer combination
then hides walls and everything that is not furniture. No copy of the furniture is made, so quantities stay right.

## Pipeline
```
1 READ       selection or ID prefix -> elements, 3D boxes, snap points, materials
2 CHECK      right project? furniture layer? one piece? -> stop or flag before drawing anything
3 PLAN       view lines, cut positions, scale, sheet grid, dimension chains, labels (all numbers, no Archicad writes)
4 DRAW       views -> settings -> dimensions -> labels -> layout
5 VERIFY     read everything back, compare with the model, write the report
```
Step 3 produces one file, `out/<object>.plan.json`, that can be read and corrected before step 4 touches the model.
Step 4 records every created element in `out/<object>.fdoc.json`, so a rerun replaces only FDOC's own work.

## Milestones
| | Build | State |
|---|---|---|
| **M0** | Live probes in `test.pln` | Done for sections; answers in `API_MAP.md` |
| **M1** | Sections, layer combination, graphic override, saved views | Done on the minibar |
| **M2** | Dimensions and level marks | Done on the minibar; the chains are written by hand in its config |
| **M3** | Labels | Done on the minibar; texts and positions are written by hand in its config |
| **M4** | A3 layout with the Enzyme title block, view titles, PDF | Next. First useful version |
| **M5** | Choose cuts, chains and label places automatically | Tested on the wardrobe and the TV bench |
| **M6** | Package as a skill beside `n3dr-translator` | After M5 |

## Pilots (all in `test.pln`, set `N3DR-MSQM5-`)
| Pilot | Size W x D x H | Reference sheet |
|---|---|---|
| Minibar `G02` with wall shelf `G01` | 775 x 525 x 918 mm, shelf top at 2002 | Minibar |
| Wardrobe `G00` | 2490 x 580 x 2900 mm | Wardrobe |
| TV bench `G03` | 2215 x 709 x 771 mm with its chair, only 4 elements | TV bench |

The nightstand has a reference sheet but no model. The earlier pilots (living table, TV cabinet, wooden table) stay in
`config/test.json` as spare tests.

## Risks
| Risk | Answer |
|---|---|
| Dimensions on Shells and Morphs may not attach | Fixed points, flagged in the report; rerun after model changes |
| Crowded dimensions and labels | Placement is calculated in paper millimetres before drawing; what does not fit goes to a detail |
| Rebuilt furniture has generic materials ("GENERIC - INTERNAL CLADDING") | "TBC" on the sheet, plus a small per-object material file the user can fill in |
| Edge radii were simplified by the Rebuilder | Noted on the sheet; never dimensioned as if exact |
| Model View Options cannot be created by any API | Use the project's existing ones (`03 Building Plans`, `05 Sections and Elevations`) |
| `test.pln` settings differ from the Enzyme template | One config file per project; template config added before office use |

## Defaults chosen (change any of them)
- A3 landscape, English, millimetres through the saved view's `Plain Millimeter` standard (project setting untouched).
- Scales 1:5 and 1:10, as in the reference.
- Wall and floor build-up is **not drawn**: the model has none. Only a floor line at level 0.
- Dimensions on `Dimensioning - Detail`, labels on `Annotation - Label`.

## Who does what (proposal, to agree before any subagent starts)
| Work | Tier | Why |
|---|---|---|
| M4 layout and title block | standard-worker | Clear spec from the reference |
| M5 automatic choices | heavy-worker | Choosing what to dimension, without clutter, is the real problem |
| Read-back reports | light-worker | Mechanical comparison |
