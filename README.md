# Furniture Auto Documentation (FDOC)

One piece of native Archicad furniture in, dimensioned and labelled detail sections out.

Status: the window (`fdoc_app.py`) and the tidy-up engine work: they read, arrange and preview any selected piece. Drawing
in Archicad is not built yet. The older script below draws the MSQM minibar only. Start with `docs/APP_PLAN.md`.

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
| `docs/PLAN.md` | Scope, drawing set, milestones, risks, open decisions |
| `docs/STYLE.md` | The measured style of the reference sheets |
| `docs/RULES.md` | Drafting rules: where to cut, what to dimension, how to label |
| `docs/API_MAP.md` | Which Tapir command does each step, and what is still unproven |
| `docs/FINDINGS.md` | What live runs showed, and which rule fixed it |
| `docs/GAPS.md` | Operations that are missing or wrong |
| `config/test.json` | Layers, view settings, favorites and pilot objects for `test.pln` |
| `config/msqm_minibar.json` | Cuts, dimension chains and label texts of the minibar |
| `fdoc/read.py`, `frame.py`, `arrange.py`, `ui.py` | Selection, views and hidden lines, placing without overlaps, window |
| `scripts/check_engine.py` | Checks the engine on every sample: no overlaps, right positions. Opens no window |
| `scripts/save_sample.py` | Copies a piece out of Archicad as a sample |
| `scripts/document.py` | Draws the sections |
| `scripts/check_env.py` | Check that the project matches the config |
| `fdoc/tapir.py` | Tapir client, copied from the Archicad Native 3D Rebuilder |

Needs Python 3 and nothing else: no packages to install. Archicad 30 with Tapir is needed to read a selection.
Samples are not in the repo, since they hold project geometry; make your own with `scripts/save_sample.py`.
