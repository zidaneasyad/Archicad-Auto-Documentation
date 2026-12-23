# API map

Tapir 2.2.0, Archicad 30. Read 2026-12-16. **Read live** = run in `test.pln` without changing it. **Listed** = in the
command catalog, not tried here.

| Step | Command | State | Note |
|---|---|---|---|
| Pick project | `GetProjectInfo` | Read live | Ports swap between projects: test was 19723 on 15 Dec, 19724 on 16 Dec |
| Elements, size | `GetDetailsOfElements`, `Get3DBoundingBoxes` | Read live | Boxes work with any window open |
| Exact corners | `GetSnapPointsOfElements` | Read live | 3D points for Slab, Wall, Column, Beam and Shell; Morph not tried |
| Plan | Floor plan, then `CreateViewsInViewMap` | Listed | |
| Elevations | `CreateElevations` | Listed | Takes depth, vertical range, name, ID. The floor plan must be the active window |
| Sections | `CreateSections` | Used before | Same rule; see the vault gap on the silent empty result |
| 3D view, top, underside | `Create3DDocuments`, `Set3DDocumentSettings` | Listed | Straight-down and straight-up views: M0 probe 6 |
| Layer combination | `CreateLayerCombinations` | Listed | |
| View settings | `SetViewSettings` | Used before | Script clients had parameters refused in the past; fall back to the MCP route |
| Parts drawn in a view | `GetSectionElements` | Listed | Also the test that only the piece is visible |
| Dimensions, ready-made | `CreateAssociativeDimensionsOnSection` | Listed | Presets: Wall, Slab, Beam, Column, Door/Window, Opening. **None for Shell or Morph** |
| Dimensions, point by point | `CreateAssociativeDimensions` | Listed | Attached to an element or fixed. No database setting: M0 probes 1 and 2 |
| Check dimension values | `GetDimensionData` | Listed | |
| Labels | `CreateLabels` | Listed | M0 probe 4 |
| Details | `CreateDetailMarkers` | Listed | Works in plan, section or elevation |
| Layout | `CreateLayouts`, `CreateDrawings` | Listed | M0 probe 5 |
| PDF | `PublishPublisherSet` | Listed | Needs a publisher set; the API cannot choose the format |

## Answers from the live run (2026-12-16, minibar)
| Question | Answer |
|---|---|
| Does a section line with limited depth isolate the piece? | Yes, with the `FDOC - Furniture` layer combination |
| Do dimensions land in a section? | Yes, when its window is active |
| Level triangles? | `CreateAssociativeDimensions`, appearance `Elevation`, one witness point, `arrowFilled` true |
| Labels attached to parts, placed freely? | Yes: `parentElementId` + all three coordinates |
| Flat timber, hatched stone, dashed equipment? | Graphic override: `fillType` Background on cut fills, `surfaceColor` on uncut surfaces, `lineType` Dashed by element ID |
| Millimetres without changing the project? | `SetViewSettings.dimensionStyle` = `Plain Millimeter` |
| Section window coordinates? | Across = project point projected on the line's direction (start to end); up = height from project zero. The section looks to the left of start to end. Confirmed on BANCEUY 2026-12-20: 8 dimensions, all equal to the model |
| Drawing position on a layout? | Archicad keeps `position` as sent: it is where the view's model origin lies on the sheet; the clip polygon is in sheet coordinates. Confirmed on BANCEUY, AC30 |
| A sheet without a title block? | `CreateLayout` with a new `masterLayoutName` makes an empty master of that size (FDOC A4 blank, 297 x 210 mm) |
| Plans per story? | `ChangeWindow` FloorPlan + `storyIndex`; dimensions land on that story; the saved view comes from the story's `StoryItem` (prefix `0.`, `1.`, ...) |
| Open a saved view? | Official MCP `switch_to_navigator_item`, path `test/FDOC - Furniture/FDOC-MB-2 Minibar Section 2` |


## Layouts (Tapir 3.1.0, read live 2026-12-23; `fdoc/sheets.py`)
| Step | Command | Note |
|---|---|---|
| Masters | `GetDatabases {types:["MasterLayout"]}`, `GetLayoutSettings {layoutDatabaseIds:[{databaseId}]}` | Size and margins in mm. Navigator ids of masters: `GetNavigatorItemTree` LayoutBook, type `MasterLayoutItem` (GAPS 24) |
| What the master holds | `GetAllElements {databases:[{databaseId}]}`, `Get2DBoundingBoxes`, `GetDetailsOfElements` | Metres, origin lower left of the paper. Free area = largest empty rectangle in the frame PolyLine, Hotspots ignored |
| Make a layout | `CreateLayout {layoutsData:[{layoutName, masterNavigatorItemId, position:"last"}]}` | The master keeps its size. `FDOC A4 blank` is made by `masterLayoutName` + `paperWidth/Height` in mm |
| Place a view | `CreateDrawings` with the saved view, `position` = where the view's model origin sits on the sheet, `clipPolygon` = window on the sheet (metres) | The manifest keeps `saved_view`, `scale`, `window`, `floor_v` per view, so layouts can be made without drawing |
| Remove | `DeleteElements` (own Drawings, from the manifest), then `DeleteNavigatorItems` (own layouts, one item per name, GAPS 25) | Never a layout or drawing that the manifest does not list |
| IFC type | `GetIFCTypeOfElements` | Read only; FDOC never sets it |

## IFC type and the page window (2026-12-23)
| Step | Command | Note |
|---|---|---|
| Read the type | `GetIFCTypeOfElements` | Per part, `ifc` in the sample/part dict |
| Change the type | `GetClassificationsOfElements`, `SetClassificationsOfElements` (item by id text from `API.GetAllClassificationsInSystem`) | Only on Draw; old item kept per element in manifest `ifc.old`; type read back, old item restored where it did not follow; undo button. GAPS 28 |
| Pages | no command: `fdoc/pages.py` (pure) + `fdoc/editor.py` (window) | Arrangement saved in manifest `arrangement`; `make_layouts(pages=...)` takes it, empty pages become empty sheets |
