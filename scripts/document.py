"""Draw or redraw the detail sections of one object.   python scripts/document.py msqm_minibar [--restyle]"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fdoc import annotate, graphics, views                             # noqa: E402
from fdoc.tapir import Tapir                                           # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
name = sys.argv[1]
obj, cfg = views.load(name)
ac, m = Tapir.for_project(cfg["project"]), views.manifest(name)
if "--restyle" in sys.argv:
    graphics.reset(ac, cfg)
print("layer combination:", views.layer_combination(ac, cfg))
print("graphic override: ", graphics.ensure(ac, obj, cfg))
views.sections(ac, obj, cfg, m)
parts = annotate.Parts(ac, obj)
st, vs = cfg["style"], cfg["views"]
combo = next(a for a in ac.call("GetAttributesByType", {"attributeType": "LayerCombination"})["attributes"]
             if a["name"] == vs["layer_combination"])
markers = [e["elementId"] for e in m["create_sections"]["elements"]]
ac.call("SetSectionsAndElevationsDetails", {"elementsWithDetails": [{"elementId": g, "details": {
    "useElementPens": False, "sectionLinePenIndex": st["cut_pen"], "sectionFillPenIndex": st["hatch_pen"],
    "sectionFillBackgroundPenIndex": -1, "useOneModelPen": True, "modelPenIndex": st["thin_pen"],
    "useUncutSurfaceFill": True, "modelUncutSurfaceFillType": "MaterialColorNonShaded"}} for g in markers]})
for v in obj["views"]:
    ac.call("ChangeWindow", {"databaseId": {"guid": m["views"][v["key"]]["database"]}})
    ac.call("ActivateLayerCombination", {"attributeId": combo["attributeId"]})
    ac.call("SetActiveGraphicalOverrideCombination", {"name": vs["graphic_override"]})
    ac.call("SetCurrentWindowDrawingScale", {"scale": v["scale"], "rebuild": True})
    ac.call("RebuildCurrentDatabase")
    print(v["key"], json.dumps(annotate.draw(ac, v, m, parts, cfg), ensure_ascii=False))
    views.save(m)
    ac.call("SetZoom", {"zoomBox": dict(zip(("xMin", "yMin", "xMax", "yMax"), v["zoom"]))})
    ac.call("SaveCurrentWindowAsImage", {"imageFilePath": str(views.ROOT / "out" / f"{name}_{v['key']}.png").replace("\\", "/")})
for v, s in zip(obj["views"], views.saved_views(ac, obj, cfg, m)):
    s = s.get("viewSettings", s)
    names = {k: s.get(k) for k in ("layerCombination", "graphicOverrideCombination", "modelViewOptions", "penSetName",
                                   "dimensionStyle", "drawingScale", "structureDisplay")}
    print(v["name"], "VIEW OK" if all(names.values()) else "HAS AN EMPTY SETTING", json.dumps(names, ensure_ascii=False))
