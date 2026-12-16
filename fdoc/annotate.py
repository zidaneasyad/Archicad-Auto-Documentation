"""Dimensions, level marks and labels of one section. Every size is read from the model, part by part."""
from __future__ import annotations

from .tapir import Tapir, TapirError
from .views import layers


class Parts:
    """Outline of each part in the section's own coordinates: u along the cut line, z up (metres)."""

    def __init__(self, ac: Tapir, obj: dict):
        ac.call("ChangeWindow", {"windowType": "FloorPlan"})   # in a section window only its visible parts are listed
        els = ac.call("GetAllElements")["elements"]
        det = ac.call("GetDetailsOfElements", {"elements": els, "fields": ["elementId", "type", "id"]})["detailsOfElements"]
        self.guid = {d["id"][len(obj["prefix"]):]: e["elementId"] for e, d in zip(els, det)
                     if d.get("id", "").startswith(tuple(obj["ids"]))}
        keys = list(self.guid)
        box = ac.call("Get3DBoundingBoxes", {"elements": [{"elementId": self.guid[k]} for k in keys]})["boundingBoxes3D"]
        self.box = {k: b["boundingBox3D"] for k, b in zip(keys, box) if "boundingBox3D" in b}

    def edge(self, part: str, edge: str, axis: str) -> float:
        a, end = ("z" if edge[0] == "z" else axis), ("Min" if edge[1] == "0" else "Max")
        hit = [b for k, b in self.box.items() if k == part or k.startswith(part + "-")]
        if not hit:
            raise TapirError(f"part {part} is not in the model")
        return (min if end == "Min" else max)(b[a + end] for b in hit)

    def point(self, spec: str, axis: str) -> float:
        return 0.0 if spec == "floor" else self.edge(*spec.rsplit(".", 1), axis)


def build(parts: Parts, view: dict, cfg: dict, have: dict) -> tuple[list, list, list]:
    """(dimensions, expected values in mm per chain, labels)."""
    ax, mm, st = view["axis"], view["scale"] / 1000.0, cfg["style"]       # mm = one paper millimetre in metres
    dim_layer, lab_layer = (have[cfg["layers"][k]]["index"] for k in ("dimension", "label"))
    look = {"layerIndex": dim_layer, "textHeight": st["text_mm"], "textPen": st["text_pen"], "linePen": st["thin_pen"],
            "textStyle": {"fontName": st["font"]}, "marker": {"type": "SlashLine45", "pen": st["cut_pen"], "size": 1.5},
            "defaultWitnessForm": "Small"}
    dims, expect, labels = [], [], []
    for c in view["chains"]:
        v = [parts.point(p, ax) for p in c["points"]]
        if c["dir"] == "v":
            part, end, off = c["at"]
            at = parts.edge(part, "u0" if end == "min" else "u1", ax) + off * mm
            ref, way, pts = {"x": at, "y": v[0]}, {"x": 0, "y": 1}, [{"x": at, "y": z} for z in v]
        else:
            at = parts.point(c["z"][0], ax) + c["z"][1] * mm
            ref, way, pts = {"x": v[0], "y": at}, {"x": 1, "y": 0}, [{"x": u, "y": at} for u in v]
        dims.append({**look, "referencePoint": ref, "direction": way, "witnessPoints": [{"coordinate": p} for p in pts]})
        expect.append([round((b - a) * 1000) for a, b in zip(v, v[1:])])
    for part, ue, ze, off in view["levels"]:
        p = {"x": parts.edge(part, ue, ax) + off * mm, "y": parts.edge(part, ze, ax)}
        dims.append({**look, "appearance": "Elevation", "elevationOrigin": "ProjectZero",
                     "elevationMarker": {"arrowFilled": True, "arrowUp": False, "plusSign": False},
                     "referencePoint": p, "direction": {"x": 0, "y": 1}, "witnessPoints": [{"coordinate": p}]})
        expect.append([round(p["y"] * 1000)])
    for l in view["labels"]:
        e = [parts.edge(l["part"], k, ax) for k in ("u0", "u1", "z0", "z1")]
        lead = l.get("leader")
        a = {"x": e[0] + (e[1] - e[0]) * l.get("fu", .5), "y": e[2] + (e[3] - e[2]) * l.get("fz", .5) + l.get("dz", 0) * mm}
        end = {"x": a["x"] + lead[0] * mm, "y": a["y"] + lead[1] * mm} if lead else a
        mid = {"x": a["x"], "y": end["y"]} if lead and lead[1] else {"x": (a["x"] + end["x"]) / 2, "y": end["y"]}
        labels.append({"parentElementId": next(g for k, g in parts.guid.items() if k == l["part"] or k.startswith(l["part"])),
                       "labelClass": "Text", "layerIndex": lab_layer, "text": l["text"], "textWay": "Horizontal",
                       "style": {"fontName": st["font"], "height": st["text_mm"], "penIndex": st["text_pen"],
                                 "justification": "Left" if lead else "Center", "usedFill": False, "usedContour": False,
                                 "anchor": "LeftMiddle" if lead else "MiddleMiddle"},
                       "leaderLine": {"hasLeaderLine": bool(lead), "framed": False, "contourOffset": 1.0 if lead else 0.0, "penIndex": st["thin_pen"],
                                      **({"arrowType": "FullCircle", "arrowVisible": True, "arrowSize": 1.0,
                                          "arrowPenIndex": st["text_pen"], "leaderShape": "Segmented",
                                          "anchorPoint": "Middle"} if lead else {})},
                       "begCoordinate": a, "midCoordinate": mid, "endCoordinate": end})
    return dims, expect, labels


def draw(ac: Tapir, view: dict, m: dict, parts: Parts, cfg: dict) -> dict:
    """Replaces this tool's own dimensions and labels in the open section; touches nothing else."""
    old = m["elements"].get(view["key"], [])
    if old:
        ac.call("DeleteElements", {"elements": [{"elementId": {"guid": g}} for g in old]})
    dims, expect, labels = build(parts, view, cfg, layers(ac))
    made, bad, wrong = [], [], []
    res = ac.call("CreateAssociativeDimensions", {"dimensionsData": dims})["elements"]
    for i, (r, want) in enumerate(zip(res, expect)):
        if "elementId" not in r:
            bad.append(f"dimension {i}: {r['error']['message'][:200]}")
            continue
        made.append(r["elementId"]["guid"])
        d = ac.call("GetDimensionData", {"elements": [r]})["dimensionsData"][0].get("witnessPoints", [])
        got = [round(w["dimensionValue"] * 1000) for w in d]
        if dims[i].get("appearance") != "Elevation":
            got = got[1:]
        if got != want:
            wrong.append({"dimension": i, "shown": got, "model": want})
    for i, r in enumerate(ac.call("CreateLabels", {"labelsData": labels})["elements"]):
        if "elementId" in r:
            made.append(r["elementId"]["guid"])
        else:
            bad.append(f"label {labels[i]['text']!r}: {r['error']['message'][:200]}")
    x0, _, x1, _ = view["zoom"]                          # drawn line: the model has no floor here (GAPS)
    inset = 0.12 * (x1 - x0)
    line = ac.call("CreatePolylines", {"polylinesData": [{"layerIndex": labels[0]["layerIndex"],
        "linePenIndex": cfg["style"]["cut_pen"], "coordinates": [{"x": x0 + inset, "y": 0}, {"x": x1 - inset, "y": 0}]}]})
    made += [e["elementId"]["guid"] for e in line["elements"] if "elementId" in e]
    m["elements"][view["key"]] = made
    return {"made": len(made), "failed": bad, "wrong_values": wrong, "chains": expect}
