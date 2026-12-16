# Plan: FDOC as a tool with its own window

Written 2026-12-16. **Steps 1, 2 and 4 are built. Step 3, drawing in Archicad, is not.** Where it differs from `PLAN.md`, this file wins: the engine and the
flow matter, not one particular piece of furniture.

## Decided by the user
- A Python script started from the Tapir menu, with its own window. It documents whatever group is selected.
- A top view of the object is used to set the section cuts.
- Four elevations by default. Each can be switched off. Custom elevations can be added for unusual objects.
- Fully offline: no AI, no web. It only talks to Archicad on the same computer.
- First work: the window with dimension, label and level style selectors, and output without overlaps.
- Still open: how layers should work (options below).

## Flow
```
1 READ     selected elements -> solid geometry, IDs, materials               (Archicad, read only)
2 VIEWS    top view -> 4 elevations + suggested cuts; user switches, drags, adds
3 STYLE    dimension / level / label style, text size, scale, view settings
4 ARRANGE  choose dimensions and labels, place them, remove every clash       (no Archicad, numbers only)
5 PREVIEW  the arranged drawing in the window, remaining problems in red
6 DRAW     views -> dimensions -> levels -> labels                            (Archicad, writes)
7 CHECK    read back, compare with the model and with step 4, show a report
```
Steps 2-5 never write to Archicad, so the user can try settings freely. Only the Draw button writes.

## Window
```
+----------------------------------------------------------------------------------+
| FDOC    project: test     34 elements selected                  [Read selection] |
+-----------------------------------------+----------------------------------------+
|  [Top] [Front] [Back] [Left] [Right]    |  VIEWS                                 |
|  [Section A] [Section B]                |  [x] Front  [x] Back  [x] Left         |
|                 Back                    |  [x] Right  [+ Custom elevation]       |
|           +-------------+               |  [x] Section A  [x] Section B  [+ Cut] |
|           |      |B     |               |----------------------------------------|
|     Left  |A-----+-----A|  Right        |  STYLE                                 |
|           |      |B     |               |  Dimension [Dimension            v]    |
|           +-------------+               |  Level     [Elevation Dimension  v]    |
|                 Front                   |  Label     [Label - Text         v]    |
|                                         |  Text 2.0 mm   Pen 1   Scale [1:10 v]  |
|  drag A / B to move a cut               |  > View settings   > Label texts       |
+-----------------------------------------+----------------------------------------+
| 0 clashes, 2 sizes left out (too small)             [Preview]   [Draw in Archicad]|
+----------------------------------------------------------------------------------+
```
- Click a tab to see that view with its dimensions and labels, before anything is drawn.
- "Front" follows the object's own rotation. One button turns it by 90 degrees if the guess is wrong.
- **View settings**: layer combination, graphic override, model view options, pen set, dimension standard. Filled from
  the project; none may stay empty, so no view becomes "Custom".
- **Label texts**: a table, one row per label: part, text, on/off. Edits are remembered for that group.

## Style selectors: what the API allows
Checked 2026-12-16 from the command schemas and a read-only look at `test.pln`.
| Selector | Filled with | Limit |
|---|---|---|
| Dimension | Dimension favorites (5 in `test`) | Archicad applies the favorite's lines and markers, **not its text size, text pen or frame**. The window therefore has its own text size and pen |
| Level | The same Dimension favorites, used as height marks; default `Elevation Dimension` | The real Level Dimension tool is **refused in sections and elevations**, so its 3 favorites cannot be offered |
| Angle | Angle Dimension favorites (1 in `test`) | Works in sections and elevations by its description, not tried live |
| Label | Label favorites (21 in `test`) | Zone, door and keynote labels are hidden from the list: they mean nothing on furniture |
| Units | Dimension standards of the project | Set on the saved view, the project setting is not touched |

## The tidy-up engine (step 4)
All sizes in paper millimetres. Text width is measured with the real font on the computer, not estimated.

**a. Choose what to dimension**
1. Take the edges of the parts that are visible or cut in this view.
2. Points closer than 1 mm become one point.
3. Build at most three chains per side: parts, main divisions, overall. Drop a chain that repeats another one.
4. A size already shown in a better view is not repeated.

**b. Give everything its own place**
| Side | Content, from the object outward |
|---|---|
| Left | Height chains |
| Top | Width chains |
| Right | Height marks, close to the surface they measure, then labels with leaders |
| Inside | Labels that fit completely inside their part |

**c. Place labels without crossings**
Right-hand labels are sorted by the height of the part they point to, then pushed apart just enough for their text.
Because the order is kept, two leaders cannot cross. Leaders end 1 mm before the text.

**d. Test every pair, then repair**
| Never allowed | Repair, in this order |
|---|---|
| Text on text | Move along its line; next free row; leave it out and report |
| Text on a line or a part edge | Move; take it outside with a leader |
| Leader across a dimension chain | Move the chain outward; move the label |
| Dimension text wider than its gap | Text outside the gap if free; merge the gap with its neighbour; leave it out and report |
| Extension line through text | Shorten the extension line |

Nothing is dropped silently: each omission is listed in the window.

**e. Lines of the model itself**
Two boards that touch can draw the same edge twice, which looks like one thick line. The tool will not change the
furniture to fix this. It counts and reports such edges; line weights are handled by pens and the graphic override.

## Label texts without AI
The model knows materials, not uses. So: material names are filled in automatically, once per material, and uses
("drawer for glasses") are typed in the table or come from an element property if the office fills one in.
Unknown material = "TBC".

## Layers: three options, not decided
| | How | For | Against |
|---|---|---|---|
| **A (suggested)** | Furniture stays where it is. Dimensions, labels and markers go on layers picked in the window. One layer combination shows only these | Changes nothing in the model; works now | A neighbour on the same layer, inside the view's depth, also appears; the tool warns |
| **B** | Same, plus new layers made by the tool for its own annotation | Easy to switch off all FDOC work | More layers in the office template |
| **C** | One layer per documented group | Perfect isolation | Moves furniture to another layer, which breaks the "never change the furniture" rule |

Steps 1-3 work with A and do not block B later.

## Code
```
fdoc_app.py        start file: reads --host / --port from Tapir, opens the window (tkinter, standard library only)
fdoc/read.py       selection -> parts                     fdoc/ui.py       window
fdoc/frame.py      front direction, views, cuts           fdoc/draw.py     Archicad writes (from views.py, annotate.py)
fdoc/arrange.py    chains, labels, clash repair           fdoc/report.py   read-back and report
```
`arrange.py` takes numbers and returns numbers. It knows neither Archicad nor the window, so it can be tested alone.
Hand-written files such as `config/msqm_minibar.json` are no longer needed; they stay as a comparison.
The finished tool is also packed into one file for the Tapir script folders.

## Build order
| Step | Result | Done when |
|---|---|---|
| **1 Window** | Read selection, top view, four elevations and two suggested cuts with on/off, style selectors | Works on any selected group, also a rotated one; writes nothing |
| **2 Tidy-up** | Automatic dimensions and labels, clash repair, preview of each view | 0 clashes in the preview at the chosen scale; every omission listed |
| **3 Draw** | Draw button, read-back, report; a second run replaces only the tool's own work | Sizes match the model within 0.5 mm; furniture unchanged; no "Custom" view |
| 4 Views | Drag cuts, custom elevations, details for small gaps | An angled custom elevation is drawn correctly |
| 5 Layers | The chosen option | after the decision |
| 6 Sheet | A3 layout | when asked for |

Steps 1-3 are the first usable version. During development the Draw button works only in `test.pln`.

## Risks
| Risk | Answer |
|---|---|
| Archicad's size box of a dimension seems to leave out its text (a height mark in `test` reads 1.2 mm tall, less than its 2.0 mm text) | Dimension texts are checked by calculation; labels can also be checked by reading their box back |
| Archicad may place a dimension text differently from the preview | Use a fixed placement method, compare once in step 3 |
| Heights in sections cannot be attached to parts (`GAPS.md` 1) | Fixed points; the report says "redraw after a model change" |
| Round or very detailed objects give too many edges | Limit chains to the main parts; warn above a set number of elements |
| A favorite may be missing in another project | The selectors only show what the open project has |
