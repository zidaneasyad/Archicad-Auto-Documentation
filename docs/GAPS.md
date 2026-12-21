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
12. **Deleting a saved view, then its Section marker, crashed Archicad 30** (BANCEUY, 2026-12-20). `DeleteNavigatorItems` on the saved view of an FDOC section succeeded, then `DeleteElements` on the section marker and its 8 dimensions in the same second closed the connection and Archicad stopped answering. FDOC now never deletes a saved view and its marker one after the other: a redraw deletes the marker only, which takes its saved views with it, and is checked with one test first.
13. **Layout paper sizes are in millimetres, layout coordinates in metres.** `CreateLayout` with `paperWidth` 0.297 made a 0.3 mm sheet that published as empty 0 x 0 pages. Send 297 x 210.
14. **Drawing titles keep their colour.** `colorMode` BlackAndWhite only changes the drawing's content. Setting every pen of the title to 1 is accepted and read back, but the title still prints light blue: pen 1 of the sheet's pen set is not black, and no command reads or sets pen colours. Workaround: the published PDF is made black and white afterwards (every colour to black, white kept), still as vectors.
16. **A Radial Dimension measures only an Arc, a Circle or a curved Wall** (test.pln, AC30, Tapir 3.0, 2026-12-21). `CreateRadialDimensions` refused the wardrobe's rounded part (2x R100) on the plan and in Section A: "elementId must be an arc, a circle or a curved wall"; a section holds no element to link to. Workaround, flagged: FDOC traces a 2D Arc on the edge, on its dimension layer, links a real Radial Dimension to it (prefix "2x R" for repeats) and reads the radius back against the model; both are in the manifest. It does not follow the model when the part changes: run FDOC again. Wanted: a Radial Dimension linked to a curved model edge in a section, as the Linear Dimension is. (15 is on the branch `fdoc-3d-document-dialog`.)
17. **A 3D Document of only the selection needs a dialog, and none can be deleted** (test.pln, AC30, Tapir 3.0, 2026-12-21). `Create3DDocuments` makes one, but its filter is by element type only, not by selection; `DeleteNavigatorItems` refuses DocumentFrom3DItem. Workaround, flagged: Dialog Surfer (own add-on, `10 Tools/Archicad Dialog Hook`) confirms Archicad's own New 3D Document dialog after "Show Selection/Marquee" (fdoc/iso.py). Switching windows drops the selection, and with nothing selected "Show Selection/Marquee" shows the whole model, so FDOC selects the object again by its element IDs first. Old 3D Documents are listed in the report for deleting by hand. Wanted: a selection filter in `Create3DDocuments` and a delete for 3D Documents.
