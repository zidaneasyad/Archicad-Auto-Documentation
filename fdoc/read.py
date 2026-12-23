"""Step 1, read: selected elements -> parts with solid geometry, and the styles the project offers. Never writes."""
from __future__ import annotations

import json
from pathlib import Path

from .tapir import Tapir, TapirError

SAMPLES = Path(__file__).resolve().parents[1] / "out" / "samples"
BATCH = 50                                                    # large 3D batches have crashed Archicad before
NOT_FURNITURE_LABEL = ("Zone", "Door", "Window", "Keynote", "Stair", "Skin")


def _find(d, key):
    """First value stored under <key>, at any depth: each element type keeps its material somewhere else."""
    if isinstance(d, dict):
        if key in d:
            return d[key]
        d = list(d.values())
    if isinstance(d, list):
        for v in d:
            hit = _find(v, key)
            if hit:
                return hit
    return None


def _ifc(ac: Tapir, some: list[dict]) -> list[str]:
    """IFC type of each element, "" for none or when the command is not there. Read only: never changes the IFC data."""
    try:
        got = ac.call("GetIFCTypeOfElements", {"elements": some})["elementIFCTypes"]
        return [g.get("ifcType", "") for g in got] if len(got) == len(some) else [""] * len(some)
    except (TapirError, KeyError, TypeError):
        return [""] * len(some)


FURNITURE, EVERYTHING, NONE = "Furniture", "All types", "(none)"


def ifc_matches(choice: str, ifc) -> bool | None:
    """Does an element of IFC type `ifc` belong to `choice` (FURNITURE, EVERYTHING or one type)? None = type unknown (older
    sample, or nothing read). Pure, so a room filter can use it too."""
    if ifc is None:
        return None
    if choice == EVERYTHING:
        return True
    if choice == NONE:
        return ifc == ""
    if choice == FURNITURE:
        return ifc.startswith(("IfcFurnishing", "IfcFurniture", "IfcSystemFurniture"))
    return ifc == choice


def ifc_summary(parts: list[dict], choice: str) -> dict:
    """{types: {type: n} of what the parts hold ("" = no IFC type, listed as NONE), match: n, other: {type: n}, unknown: n}.
    Nothing here removes a part."""
    types, other, match, unknown = {}, {}, 0, 0
    for p in parts:
        t = p.get("ifc")
        if t is None:
            unknown += 1
            continue
        types[t or NONE] = types.get(t or NONE, 0) + 1
        if ifc_matches(choice, t):
            match += 1
        else:
            other[t or NONE] = other.get(t or NONE, 0) + 1
    return {"types": types, "match": match, "other": other, "unknown": unknown}


def ifc_choices(parts: list[dict]) -> list[tuple[str, int]]:
    """[(choice, how many parts)]: Furniture first, then All types, then every other type found, most first."""
    t = ifc_summary(parts, EVERYTHING)["types"]
    rest = sorted(((k, n) for k, n in t.items() if not ifc_matches(FURNITURE, "" if k == NONE else k)), key=lambda x: (-x[1], x[0]))
    return [(FURNITURE, sum(n for k, n in t.items() if ifc_matches(FURNITURE, "" if k == NONE else k))), (EVERYTHING, sum(t.values())), *rest]


def parts(ac: Tapir, ids: list[dict]) -> list[dict]:
    """[{guid, id, type, material, faces}]; a face is a list of loops (outline first, then holes) of mm points."""
    names = {a["attributeId"]["guid"]: a["name"]
             for a in ac.call("GetAttributesByType", {"attributeType": "BuildingMaterial"})["attributes"]}
    out, made_of = [], {}                                     # profile -> parts whose material is inside that profile
    for i in range(0, len(ids), BATCH):
        some = [{"elementId": e["elementId"]} for e in ids[i:i + BATCH]]
        for e, d, g, t in zip(some, ac.details(some), ac.geometry(some), _ifc(ac, some)):
            faces = []
            for b in g.get("bodies", []):
                v = [(p["x"] * 1000, p["y"] * 1000, p["z"] * 1000) for p in b["vertices"]]
                for f in b["polygons"]:
                    loops = [f["vertexIds"]] + [h["vertexIds"] if isinstance(h, dict) else h for h in f.get("holes") or []]
                    faces.append([[v[k] for k in lp] for lp in loops])
            if faces:
                m = _find(d.get("details"), "buildingMaterialId") or {}
                prof = _find(d.get("details"), "profileId") if not m else None
                if prof:
                    made_of.setdefault(prof["guid"], []).append(len(out))
                out.append({"guid": e["elementId"]["guid"], "id": d.get("id", ""), "type": d.get("type", ""), "layer": d.get("layerIndex"), "floor": d.get("floorIndex"),
                            "material": names.get(m.get("guid"), ""), "ifc": t, "faces": faces})
    if made_of:
        got = ac.call("GetProfiles", {"attributeIds": [{"attributeId": {"guid": g}} for g in made_of]})["profiles"]
        for who, p in zip(made_of.values(), got):             # several materials in one profile: name them all
            found = dict.fromkeys(names.get(s["buildingMaterialId"]["attributeId"]["guid"], "") for s in p.get("skins", []))
            for k in who:
                out[k]["material"] = " + ".join(n for n in found if n)
    return out


def styles(ac: Tapir) -> dict:
    """Names for the selectors, straight from the open project."""
    fav = lambda t: ac.call("GetFavoritesByType", {"elementType": t})["favorites"]                    # noqa: E731
    att = lambda t: sorted(a["name"] for a in ac.call("GetAttributesByType", {"attributeType": t})["attributes"])  # noqa: E731
    return {
        "dimension": fav("Dimension"),
        "radial": fav("RadialDimension"),
        "angle": fav("AngleDimension"),
        "label": [n for n in fav("Label") if not any(w in n for w in NOT_FURNITURE_LABEL)],
        "units": [s["name"] for s in ac.call("GetDimensionStandards")["dimensionStandards"]],
        "layer": att("Layer"),
        "layer_combination": att("LayerCombination"),
        "graphic_override": [c["name"] for c in ac.call("GetGraphicOverrideCombinations")["graphicOverrideCombinations"]],
        "mvo": [o["name"] for o in ac.call("GetModelViewOptions")["modelViewOptions"]],
        "pen_set": att("PenTable"),
        "stories": [{"index": q["index"], "name": q.get("name", ""), "level": q["level"] * 1000}
                    for q in ac.call("GetStories")["stories"]],
        "cut_plane": _cut_plane(ac),
        **_layer_shows(ac),
    }


def _layer_shows(ac: Tapir) -> dict:
    """Which layers each layer combination shows, to pick one that shows the selection and its annotation."""
    try:
        layers = ac.call("GetAttributesByType", {"attributeType": "Layer"})["attributes"]
        lcs = ac.call("GetAttributesByType", {"attributeType": "LayerCombination"})["attributes"]
        got = ac.call("GetLayerCombinations", {"attributes": [{"attributeId": a["attributeId"]} for a in lcs]})["layerCombinations"]
    except TapirError:
        return {}
    by = {a["attributeId"]["guid"]: a["name"] for a in layers}
    return {"layer_names": {str(a["index"]): a["name"] for a in layers},
            "layer_shows": {c["layerCombination"]["name"]: [by.get(q["attributeId"]["guid"], "") for q in c["layerCombination"]["layers"]
                                                           if not q.get("isHidden")] for c in got if "layerCombination" in c}}


def _cut_plane(ac: Tapir) -> dict:
    """Archicad's floor plan cut plane, in mm: the cut height above each story, and how far under it a plan shows."""
    try:
        c = ac.call("GetProjectPreferences", {"preferenceTypes": ["FloorPlanCutPlane"]})["floorPlanCutPlane"]
        return {"cut": c["cutPlaneHeight"] * 1000, "below": -c["bottomLevel"]["offset"] * 1000 if not c["bottomLevel"]["relativeStory"] else 0.0}
    except (TapirError, KeyError, TypeError):
        return {"cut": 1100.0, "below": 0.0}


def selection(ac: Tapir) -> list[dict]:
    ids = ac.selected()
    if not ids:
        raise TapirError("Nothing is selected in Archicad. Select the furniture, then read again.")
    got = parts(ac, ids)
    if not got:
        raise TapirError("The selected elements have no 3D body.")
    return got


def around(ac: Tapir, p: list[dict], reach: float = 400, most: int = 200) -> list[dict]:
    """Elements near these parts, on layers that are visible now: the background of elevations and sections."""
    mine = {x["guid"].lower() for x in p}
    pts = [q for x in p for f in x["faces"] for lp in f for q in lp]
    lo, hi = [min(q[k] for q in pts) for k in range(3)], [max(q[k] for q in pts) for k in range(3)]
    ids = [{"elementId": e["elementId"]} for e in ac.api("GetAllElements")["elements"] if e["elementId"]["guid"].lower() not in mine]
    if ids:
        ids = ac.call("FilterElements", {"elements": ids, "filters": ["IsVisibleByLayer"]})["elements"]
    close = []
    for i in range(0, len(ids), 500):
        for e, b in zip(ids[i:i + 500], ac.call("Get3DBoundingBoxes", {"elements": ids[i:i + 500]})["boundingBoxes3D"]):
            b = b.get("boundingBox3D")
            if b:
                gap = max(max(b[a + "Min"] * 1000 - h, g - b[a + "Max"] * 1000) for a, g, h in zip("xyz", lo, hi))
                if gap < reach:
                    close.append((gap, len(close), e))
    return [x for x in parts(ac, [e for *_, e in sorted(close)[:most]]) if x["type"] not in ("Zone", "Opening")]


def save_sample(name: str, p: list[dict], s: dict, near: list[dict]) -> Path:
    if not p:
        raise TapirError(f"{name}: no matching elements")
    SAMPLES.mkdir(parents=True, exist_ok=True)
    f = SAMPLES / f"{name}.json"
    f.write_text(json.dumps({"parts": p, "styles": s, "around": near}), "utf-8")
    return f


def samples() -> list[str]:
    return sorted(f.stem for f in SAMPLES.glob("*.json")) if SAMPLES.exists() else []


def load_sample(name: str) -> tuple[list[dict], dict, list[dict]]:
    d = json.loads((SAMPLES / f"{name}.json").read_text("utf-8"))
    return d["parts"], d["styles"], d.get("around", [])
