"""Views of one object: layer combination and sections, recorded in the object's manifest."""
from __future__ import annotations

import json
from pathlib import Path

from .tapir import Tapir, TapirError

ROOT = Path(__file__).resolve().parents[1]


def load(name: str) -> tuple[dict, dict]:
    obj = json.loads((ROOT / "config" / f"{name}.json").read_text("utf-8"))
    return obj, json.loads((ROOT / "config" / obj["project_config"]).read_text("utf-8"))


def manifest(name: str) -> dict:
    p = ROOT / "out" / f"{name}.fdoc.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else {"object": name, "views": {}, "elements": {}}


def save(m: dict) -> None:
    (ROOT / "out" / f"{m['object']}.fdoc.json").write_text(json.dumps(m, indent=1), "utf-8")


def layers(ac: Tapir) -> dict[str, dict]:
    return {a["name"]: a for a in ac.call("GetAttributesByType", {"attributeType": "Layer"})["attributes"]}


def layer_combination(ac: Tapir, cfg: dict) -> str:
    """Only furniture and its annotation visible. Uses the project's own layers."""
    name, have = cfg["views"]["layer_combination"], layers(ac)
    if any(a["name"] == name for a in
           ac.call("GetAttributesByType", {"attributeType": "LayerCombination"})["attributes"]):
        return "exists"
    show = {cfg["layers"][k] for k in ("furniture", "dimension", "label")}
    ac.call("CreateLayerCombinations", {"layerCombinationDataArray": [{"name": name, "layers": [
        {"attributeId": a["attributeId"], "isHidden": n not in show, "isLocked": False, "isWireframe": False,
         "intersectionGroupNr": 1} for n, a in have.items()]}]})
    return "created"


def sections(ac: Tapir, obj: dict, cfg: dict, m: dict) -> None:
    todo = [v for v in obj["views"] if v["key"] not in m["views"]]
    if not todo:
        return
    ac.call("ChangeWindow", {"windowType": "FloorPlan"})          # creation fails from any other window
    before = {d["databaseId"]["guid"] for d in ac.call("GetDatabases", {"types": ["Section"]})["databases"]}
    marker = layers(ac)[cfg["layers"]["section_marker"]]["index"]
    xy = lambda p: {"x": p[0], "y": p[1]}                          # noqa: E731
    res = ac.call("CreateSections", {"sectionsData": [
        {"startCoordinate": xy(v["start"]), "endCoordinate": xy(v["end"]), "depth": v["depth"], "name": v["name"],
         "id": v["id"], "floorIndex": 0, "details": {"useElementPens": True, "storyHandleAppearance": "None"}}
        for v in todo]})
    new = [d for d in ac.call("GetDatabases", {"types": ["Section"]})["databases"]
           if d["databaseId"]["guid"] not in before]
    for v in todo:
        hit = [d for d in new if d["referenceId"] == v["id"]]
        if len(hit) != 1:
            raise TapirError(f"section {v['id']} not found after creation: {json.dumps(res)[:400]}")
        m["views"][v["key"]] = {"database": hit[0]["databaseId"]["guid"], "id": v["id"], "scale": v["scale"]}
    ac.call("SetDetailsOfElements", {"elementsWithDetails": [
        {"elementId": e["elementId"], "details": {"layerIndex": marker}} for e in res["elements"]]})
    m["create_sections"] = res
    save(m)


def _tree(ac: Tapir, kind: str) -> list[dict]:
    out = []

    def walk(n: dict) -> None:
        n = n.get("navigatorItem", n)
        out.append(n)
        for c in n.get("children") or []:
            walk(c)
    walk(ac.api("GetNavigatorItemTree", {"navigatorTreeId": {"type": kind}})["navigatorTree"]["rootItem"])
    return out


def saved_views(ac: Tapir, obj: dict, cfg: dict, m: dict) -> list[dict]:
    """One saved view per section with every setting named. Returns the settings read back."""
    s = cfg["views"]
    tree = _tree(ac, "ViewMap")
    shelf = next((n for n in tree if n.get("name") == s["folder"]), None)
    if not shelf:
        ac.api("CreateViewMapFolder", {"folderParameters": {"name": s["folder"]}})
        shelf = next(n for n in _tree(ac, "ViewMap") if n.get("name") == s["folder"])
    source = {str(n.get("prefix", "")) + "|" + str(n.get("uiId", "")) + "|" + str(n.get("name", "")): n
              for n in _tree(ac, "ProjectMap")}
    for v in obj["views"]:
        rec = m["views"][v["key"]]
        if "view" not in rec:
            src = next(n for k, n in source.items() if v["id"] in k or v["name"] in k)
            ac.call("CreateViewsInViewMap", {"viewsData": [{
                "navigatorItemId": src["navigatorItemId"], "parentNavigatorItemId": shelf["navigatorItemId"],
                "name": v["name"]}]})
            rec["view"] = next(n for n in _tree(ac, "ViewMap")
                               if n.get("name") == v["name"])["navigatorItemId"]["guid"]
            save(m)
        x0, y0, x1, y1 = v["zoom"]
        res = ac.call("SetViewSettings", {"navigatorItemIdsWithViewSettings": [{
            "navigatorItemId": {"guid": rec["view"]}, "viewSettings": {
                "modelViewOptions": s["mvo_section"], "layerCombination": s["layer_combination"],
                "dimensionStyle": s["dimension_standard"], "penSetName": s["pen_set"],
                "graphicOverrideCombination": s["graphic_override"], "drawingScale": v["scale"],
                "structureDisplay": "EntireStructure", "zoom": {"xMin": x0, "yMin": y0, "xMax": x1, "yMax": y1},
                "saveFlags": {"zoom": True, "displayOptions": True, "layers": True, "drawingScale": True,
                              "dimensions": True, "penSet": True, "structureDisplay": True}}}]})
        bad = [r for r in res.get("executionResults", []) if not r.get("success")]
        if bad:
            raise TapirError(f"view {v['name']}: {bad}")
    got = ac.call("GetViewSettings", {"navigatorItemIds": [
        {"navigatorItemId": {"guid": m["views"][v["key"]]["view"]}} for v in obj["views"]]})
    return got["viewSettings"]
