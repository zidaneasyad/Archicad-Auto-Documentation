# Gaps

Asked / what the API could do / workaround. Copy an entry to the vault's `30 Gaps` once it is confirmed live.

1. **Heights in a section cannot be attached to parts** (tried live 2026-12-16, Tapir 2.2.0, Archicad 30).
   Asked: attach a height dimension to the ends of a Wall. API: the section presets attach only to Wall faces
   (widths; node type 130/131) and Slab faces (heights; node type 430). Attaching by snap-point index failed, and so did
   288 combinations of node type, status and index. Workaround: fixed points at the model's exact edges; rerun
   `document.py` after a model change. Open: attach at least the widths with the Wall preset.
2. **No dimension preset for Shells or Morphs in sections** (command description). Same workaround.
3. **`GetCutPolygonsOfElements` fails on Beams, Columns and some Shells** with "Failed to get the building material of a
   body" (live). Workaround: 3D bounding boxes, exact for boards that are square to the cut.
4. **Two commands share the name `CreateViewMapFolder`**: Archicad's own (`API.`) and Tapir's, with different
   parameters. `view_...` in the MCP list is Archicad's own, `navigator_...` is Tapir's. Use `Tapir.api()` for the first.
5. **`GetAllElements` in a section window returns only what that section shows.** Open the floor plan first.
6. **The model has no wall or floor behind the MSQM set**, so the reference's wall and floor build-up is not drawn.
7. **Model View Options cannot be created** (vault `gap-mvo-combination-cannot-create-edit`). Use the project's own.
8. **Radial dimensions: only arcs, circles and curved walls, and only on the floor plan, a worksheet or a detail**
   (description of `CreateRadialDimensions`, Tapir 2.2.0; not tried live). Asked: dimension the rounded corner of a slab or
   shell, also in a section or elevation. The window previews them all. Open for step 3: what to do for the others.
9. **Level Dimension is refused in sections and elevations.** Workaround: a Dimension with the appearance `Elevation`.
10. **Dimension favorites do not bring their text size, pen and frame.** Those are sent separately.
11. **Angle dimensions are static but do work in sections and elevations** (description of `CreateAngleDimensions`, Tapir
    2.2.0; not tried live). It needs two lines of two points and a point on the arc, which is what `Drawing.angles` holds.
