# Furniture Auto Documentation (FDOC)

One piece of native Archicad furniture in, dimensioned and labelled detail sections out.

Status: the window (`fdoc_app.py`) reads, arranges and previews any selected piece, draws it in Archicad as a named view set,
and puts the views on layouts. The older script below draws the MSQM minibar only. Start with `docs/APP_PLAN.md`.

![The window: section lines on the top view](docs/images/window-top.png)

## Use it from Archicad
1. Download one of the two versions. Each is one file:
   - [`tapir/FDOC_Tapir.py`](tapir/FDOC_Tapir.py): plans, sections, elevations, dimensions and labels. Needs only Tapir.
   - [`tapir/FDOC_Tapir_Iso.py`](tapir/FDOC_Tapir_Iso.py): the same, plus four isometric 3D Documents from the object's
     top corners, with dimensions and labels. Archicad has no API for a 3D Document of only the selection, so this
     version also needs the [Dialog Surfer](https://github.com/zidaneasyad/Archicad-Dialog-Surfer) add-on (0.4 or later; the first build also works) loaded in
     Archicad; without it FDOC skips the isometric views and says so.
2. Add it to the scripts of the Tapir palette.
3. Select a piece of furniture, start the script, pick the project and click **Read selection**.

4. **Draw in Archicad** makes the views with dimensions and labels, in the View Map only or also on layouts.

## Layouts
- Choose the master layout on the **Layouts** page. The blue area shows where drawings may go; drag its edges.
- **Layout preview** opens the page editor, before or after drawing: drag drawings within a page or to another page, snap,
  centre, space evenly, add or delete pages. Kinds of drawings are not mixed on a page. Before the first draw its button
  draws the views and then makes the layouts.
- Layout names and IDs are set there: one rule for all pages (`#` = page number, `##` = 01, `<type>` = Plans, Elevations ...),
  or a name and ID typed for one page. Without an ID Archicad numbers the layout.
- Drawings on the layouts keep the colours of their saved views.
- FDOC warns when a drawing does not fit the page. It never changes a scale by itself.
- **IFC type** sets the type of all selected elements, by their classification, when you draw.

FDOC never moves or reshapes the furniture. A second run replaces only what the first one made. Settings and label texts are kept in `Documents/FDOC`.

## Test drawings
Made by the tool without any manual correction. More in [`docs/images`](docs/images).

| | |
|---|---|
| ![Wardrobe](docs/images/wardrobe.png) Wardrobe: units side by side, a section through each | ![Armchair](docs/images/armchair.png) Armchair: radii, angles, bends |
| ![Minibar](docs/images/minibar.png) Minibar: drawers, a separate shelf above | ![TV cabinet](docs/images/tv-cabinet.png) TV cabinet: rounded body |
| ![Wooden table](docs/images/wooden-table.png) Table: plan seen from above | ![Detail](docs/images/detail.png) An enlarged detail of a section |

## Run from source
```
python fdoc_app.py                                 # window; reads the selection in Archicad
python fdoc_app.py --sample Minibar                # window with a saved piece, no Archicad needed
```

```
python scripts/document.py msqm_minibar            # draw, or redraw after a change
python scripts/document.py msqm_minibar --restyle  # also rebuild the graphic override from config/test.json
```

| Path | What it is |
|---|---|
| `tapir/FDOC_Tapir.py`, `tapir/FDOC_Tapir_Iso.py` | The window as one file, without and with the isometric views (`fdoc/iso.py`), built by `scripts/build_tapir.py`. Do not edit them; change `fdoc/` and build again |
| `docs/PLAN.md` | Scope, drawing set, milestones, risks, open decisions |
| `docs/STYLE.md` | The measured style of the reference sheets |
| `docs/RULES.md` | Drafting rules: where to cut, what to dimension, how to label |
| `docs/API_MAP.md` | Which Tapir command does each step, and what is still unproven |
| `docs/FINDINGS.md` | What live runs showed, and which rule fixed it |
| `docs/GAPS.md` | Operations that are missing or wrong |
| `config/test.json` | Layers, view settings, favorites and pilot objects for `test.pln` |
| `config/msqm_minibar.json` | Cuts, dimension chains and label texts of the minibar |
| `fdoc/read.py`, `frame.py`, `arrange.py`, `ui.py` | Selection, views and hidden lines, placing without overlaps, window |
| `fdoc/sheets.py`, `pages.py`, `editor.py`, `ifcset.py` | Master layouts and placing, page arrangement, page editor, IFC type |
| `scripts/check_sheets.py` | Checks the page arrangement and the editor, without Archicad |
| `scripts/check_engine.py` | Checks the engine on every sample: no overlaps, right positions. Opens no window |
| `scripts/save_sample.py` | Copies a piece out of Archicad as a sample |
| `scripts/document.py` | Draws the sections |
| `scripts/check_env.py` | Check that the project matches the config |
| `fdoc/tapir.py` | Tapir client, copied from the Archicad Native 3D Rebuilder |

Needs Python 3 and nothing else: no packages to install. Archicad 30 with Tapir is needed to read a selection.
Samples are not in the repo, since they hold project geometry; make your own with `scripts/save_sample.py`.
