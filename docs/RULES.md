# Drafting rules

How a piece of furniture becomes a drawing. This is the part worth keeping: the sheets are proofs of the rules.
Drafts (confidence L) unless marked **[MB]** = used on the MSQM minibar, 2026-12-16, or **[REF]** = seen on the reference sheets.

## V. Views
| ID | Rule |
|---|---|
| V1 | Front = the face with the most doors, drawers or open recesses. If none stands out, the longest face. The user can override it. |
| V2 | Elevation line: just outside the piece, length = piece width, depth limit just behind it. |
| V3 | Section A crosses the width, section B the depth. Try several positions and keep the one that crosses the most different parts. |
| V4 | Never cut along the inside of a board parallel to the cut, or down the centre of a leg. Move the cut to the nearest clear space. |
| V6 | **[MB][REF]** Depth section goes through the main content (the fridge); front section goes through the drawers, so every drawer box is cut. |
| V7 | **[MB]** Looking direction: the line runs so that the back of the piece is on the left in the depth section. |
| V5 | Two opposite sides that match within 1 mm: draw one, title it for both. |

## D. Dimensions
| ID | Rule |
|---|---|
| D1 | Three chains outward from the piece: part positions, main divisions, overall. Overall is always outermost. |
| D2 | Each size appears once on the sheet, in the view that shows it best. |
| D3 | Widths on the front, depths on the side, heights on the front or a section. Board thickness only in sections and details. |
| D4 | Points closer than 1 mm are one point. |
| D5 | A gap too narrow for its text at the sheet scale goes to a detail, not into the chain. |
| D6 | Attach to the element when Archicad allows it. Otherwise use a fixed point and flag it. |
| D8 | **[MB]** Main height chain: floor, then the top of each body part. A shadow gap (5 mm) is counted in the part above it and not shown separately. |
| D9 | **[MB][REF]** Drawer heights get their own chain, nearer to the piece than the main heights. |
| D10 | **[MB][REF]** Worktop and shelf surfaces get a filled black level triangle. |
| D11 | **[MB]** A point is written as part + edge (`G02-010-02.z1`), never as a number, so a rerun follows the model. |
| D7 | Leaning legs: dimension the foot and the top position, plus the angle. Round parts: diameter. |

## L. Labels
| ID | Rule |
|---|---|
| L1 | **[MB][REF]** Say what the space is for first (`DRAWER FOR GLASS/ MUGS`), then the main materials once (`TIMBER VENEER JOINERY`). |
| L2 | **[MB][REF]** CAPITALS, Arial Narrow 2.0 mm, no material codes. |
| L3 | **[MB][REF]** Text sits inside the space it names. Only thin parts get a leader: a dot on the part, horizontal or one right-angle bend. |
| L4 | **[MB]** Leader texts stand between the piece and the outer dimension chain, so no leader crosses a chain. |
| L5 | Material not known from the model or the material file: "TBC". |

## S. Sheet
| ID | Rule |
|---|---|
| S1 | One scale for all main views. Details have their own. |
| S2 | Front, sides and sections share a floor line. Plan and front share their left and right edges. |
| S3 | Cut parts get the heaviest line and their material's fill; what lies beyond is light. |

## T. Tidy-up rules built into `fdoc/arrange.py`
Marked **[E]** = checked by `scripts/check_engine.py` on six samples (504 drawings, scales 1:5-1:20, text 2.0 and 3.5 mm).
| ID | Rule |
|---|---|
| T1 | **[E]** Each side has one job: heights left, widths above each body, height marks and leaders right, short texts inside their part. |
| T2 | An edge is worth a dimension when it runs across at least 18 % of the body; 55 % makes it a main division. An outline edge counts from 10 %, both sides added up; under 1 % slope counts as level. |
| T3 | **[E]** A number needs its own width plus 0.8 mm. If not, the weaker of the two edges is dropped and listed; only the outer gaps may carry their number outside, and not on another chain. Slashes, dots and arrows count as occupied space. |
| T4 | Pieces more than 60 mm apart in height (shelf above cabinet) get their own width chains and height mark. |
| T5 | **[E]** An extension line starts after the chain before it, so it never runs through that chain's numbers. |
| T6 | **[E]** Right-hand labels keep the order of the points they refer to, so leaders cannot cross each other. A leader never runs along an edge; crossing a part edge is allowed but avoided. When it would cross more than four, or has no free line, the label stands beside its part. |
| T7 | Inner sizes already shown in another view are not repeated. Sections are arranged first. Exception: a view that would keep only overall sizes. |
| T8 | When rounded parts do not add up to the overall size, the notes say so. |
| T9 | **[E]** Each different radius is dimensioned once per view, with its count ("4x R51"). Concentric arcs of one corner: only the outer one; the rest goes to the notes. At most six per view, none smaller than 2 mm on paper. |
| T10 | Archicad's mesh pieces touch the true circle at their middles, so a radius is measured from the centre to the middle of a piece, not to a corner (that gives 0.4 % too much). Compared with the exact arcs of slabs, shells and walls on four samples, 2026-12-16. |
| T11 | A drawn line crops the view to its own length. The place where the view stops is not an edge: it gets no dimension, and there is no overall width. |
| T12 | Surroundings are background: pale, always behind the furniture, clipped at the cut or at the furniture's front. No dimensions or labels, not part of the overlap check; texts over them get a white backing. |
| T13 | Three or more level edges above each other in part of the width (shelves, drawers) are a unit: own height chain inside it, and a suggested section through it. |
| T14 | **[E]** Edges less than 0.75 mm apart are one edge with one value in all views: largest flat face, else the exact arc, else the longest edge. Overall sizes run to the outermost surface. |
| T15 | Round parts up to 80 mm, longer than five times their width, are dimensioned to the centre line. |
| T16 | Sloping edges longer than 15 % of the view and 12 mm on paper get an angle to the upright or the level. Angles less than 1.5 degrees apart (the two sides of a tapering part) are shown once. |
| T19 | An object over several stories gets a plan per story (window option, on by default), cut like Archicad's floor plan cut plane: its cut height above the story, nothing below the story's floor. Above the object's top: seen from above. |
| T20 | FDOC's annotation and markers go on its own layers (`FDOC - Dimensions`, `FDOC - Labels`, `FDOC - Markers`) and its saved views use its own layer combination `FDOC - Object`: the object's layers plus those three. Archicad adds a new layer hidden to every existing combination, so the building's plans never show FDOC's work (test.pln, 2026-12-21: 0 of 11 project combinations show them). |
| T18 | The plan is cut through the body: at a height where parts of at least 60 mm high together reach across 90 % of the footprint. No such height (a table): seen from above. |
| T17 | **[E]** A detail has its own scale, always larger than its view, and may repeat sizes. It follows its view when that is moved or turned. |
| T21 | Archicad treats an element on a hidden layer as locked: it can't be deleted or moved to another layer, and the API reports "the element itself is locked". A run therefore works inside FDOC's own layer combination, shows for a moment the layers of what it removes, places markers straight on `FDOC - Markers` through the tool's default layer, and puts the user's layer combination and tool defaults back at the end (test.pln, 2026-12-21). |
| T22 | A rerun finds its earlier records by overlap: a record is the same object when half of the smaller set of parts is shared. All such records are merged, their views removed, and anything that fails to go stays in the record for the next run. A run never leaves another run's views behind (test.pln: 0 duplicates after 3 reruns). |
| T23 | A saved view stores its zoom with `ignoreSavedZoom: false` and 10 % of air around the object and its dimensions; otherwise Archicad opens it fitted to the model and cuts off the dimensions. Sheets are optional (off by default): FDOC's job is the views. |
| T24 | The views show the model as it is: no override by material: FDOC's one override combination `FDOC - As Modelled`, which has no rules, and sections and elevations use the elements' own surfaces. Only the annotation follows the P25003 detail sheets: dimensions Arial Narrow 2.8 mm black with slash ticks, levels a filled triangle with the value above, labels uppercase Arial 2.4 mm with a dot and a straight leader (measured from `P25003-ENZ-INT-CD-7117 Minibar.pdf`). |
| T25 | Labels in Archicad are real Label elements tied to their part, with plain editable text: the user edits them afterwards in Archicad. FDOC never locks them, and a rerun keeps a label whose text the user changed instead of writing over it. |
| T26 | One FDOC layer combination and one FDOC graphic override combination per project: `FDOC - Object` and `FDOC - As Modelled`. Every Draw adds its object's layers to `FDOC - Object` and keeps what it already showed, so every documented object stays visible in every FDOC view; View Map folders stay one per set. |
| T27 | Radius and angle dimensions the preview shows are placed in Archicad too: Angle Dimensions as static dimensions on the edges, Radial Dimensions on a traced Arc (GAPS 16). Each is read back against the model. |
| T28 | Delete a kind at a time, the content of a view before its marker: drawings, then every kind of dimension, then FDOC's traced arcs, then markers. A DeleteElements call that mixed markers with the radial dimensions and arcs inside their views failed for all 13 elements; the same elements one kind at a time deleted (test.pln, 2026-12-21). |
| T29 | FDOC's views always get `FDOC - Object` and `FDOC - As Modelled`, never the window's last choice: a saved "01 Site" from an older window hid every FDOC layer in the views. `FDOC - As Modelled` holds one rule, "FDOC - Black Lines": every model and 2D element's lines, markers and texts in a black pen of the view's pen set, colour only, so each line keeps its thickness. Section and elevation markers on the plan: size 2.0, text 2.0 mm. |
| T30 | The plan stays tidy: no labels on the plan (preview and Archicad); section and elevation markers with one head and short stubs, no line across. Archicad keeps `showLineAtMiddle` false only once `continuous` is false, so FDOC sets them in two `SetSectionsAndElevationsDetails` calls (CreateSections ignored both, test.pln 2026-12-21). The head goes on the end of the line with fewer of the plan's texts within 12 mm of paper; uncropped lines and the elevation offset reach past the plan's annotation. The sections' range and depth limit lines stay: they are part of the marker and hiding them changes what the section shows. |
| T31 | Labels in sections and elevations are Archicad Text Labels: the preview's text (uppercase, editable later) in the preview's font and size (the dimensions' Arial Narrow, the window's text height), so Archicad matches the preview, always horizontal (`textWay` Horizontal: Archicad's default Parallel turned a label along a slanted part, 2026-12-21), a FullCircle dot and a straight segmented leader, no frame, tied to the part (parentElementId) where Archicad allows it, else free; on FDOC - Labels through the Label tool default during the run. A label without a leader gets no anchor: Archicad refused it (2026-12-21). Labels are deleted with the dimensions, before the markers (T28). |

| T32 | Isometric views: four 3D Documents from the object's top corners (front left, front right, back right, back left; never from below), the azimuth taken from the object's own front. The projection matrix (Get3DDocumentSettings) maps model points onto the 3D Document. Archicad's isometric keeps the three axes at full length, so overall width, depth and height go along the projected axes and read true lengths, each read back against the model. Labels: the Front view's texts, the dot on the biggest face of the part the camera sees (a ray test against the other parts' faces, holes included); a part hidden from that corner gets no label and a note. |
