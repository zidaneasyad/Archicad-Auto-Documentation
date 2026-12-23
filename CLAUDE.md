# FDOC: agent rules for this repo

- Read `docs/PLAN.md` first, then `docs/RULES.md`. Run `python scripts/check_env.py` before any live work.
- Live writes go to `test.pln` only, never `BMS.pln`. Pick the project by name (`Tapir.for_project`), never by port.
- One agent writes to a live model at a time.
- Never move, change, duplicate or delete the furniture. FDOC only adds views, annotation and layouts. One exception (user, 2026-12-23): the classification that sets the IFC type chosen in the window.
- Delete only what the object's manifest (`out/<object>.fdoc.json`) says FDOC made.
- Use the real tool: Elevation, Section, Dimension, Label, Detail, Drawing. No lines or text posing as dimensions.
- No view on "Custom": each has a named layer combination, graphic override, MVO, pen set, scale and structure display.
- Never invent a material or a size. Unknown = "TBC" on the sheet and a line in the report.
- Every dimension is compared with the model geometry after it is placed.
- New drafting findings go in `docs/RULES.md` with evidence; API problems go in `docs/GAPS.md`.
- Tests: acceptance only, on the real pilots, one run per milestone.
