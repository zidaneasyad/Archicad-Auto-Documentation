"""Draws the arranged views into Archicad: real Sections, Elevations and story plans, a saved view with every setting
named for each, real Dimension elements, and, on request, the layouts (fdoc/sheets.py).

Archicad's section and elevation windows measure across along the marker line (a project point projected on the line's
direction, start to end) and up from project zero; the marker looks to the left of start to end. The engine measures
across from the object's own origin along the same direction, so the two differ by one constant per view.
Everything made is written to a manifest; the next run deletes exactly that and nothing else.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path

from . import ifcset
from . import sheets as sh
from .sheets import tree as _tree
from .tapir import Tapir, TapirError

FOLDER = "FDOC"
MARKERS = "FDOC - Markers"
OWN_LC = "FDOC - Object"                       # one per project: every documented object's layers and FDOC's
OWN_GO = "FDOC - As Modelled"                  # one per project: no rules, the model as it is
MANIFESTS = Path.home() / "Documents" / "FDOC" / "drawn"


def look(text_mm=2.0, pen=1) -> dict:
    return {"textHeight": text_mm, "textPen": pen, "linePen": pen, "textStyle": {"fontName": "Arial Narrow"},
            "marker": {"type": "SlashLine45", "pen": pen, "size": 1.5}, "defaultWitnessForm": "Small"}


def _attr(ac: Tapir, kind: str) -> dict[str, dict]:
    return {a["name"]: a for a in ac.call("GetAttributesByType", {"attributeType": kind})["attributes"]}


class Frame:
    """Engine view coordinates (u across, v up, mm) -> the Archicad window of that view (metres)."""

    def __init__(self, model, view, shown, margin=150.0):
        self.view, self.kind = view, view.kind
        if view.kind == "plan":
            a = model.angle
            self.to = lambda u, v: tuple(c / 1000 for c in model.world((u, v)))          # noqa: E731
            self.dirs = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
            return
        lx, ly = view.look
        d = (ly, -lx)
        pts = [q for p in model.parts for f in p["faces"] for lp in f for q in lp]
        far, near = max(q[0] * lx + q[1] * ly for q in pts), min(q[0] * lx + q[1] * ly for q in pts)
        w = view.cut if view.kind == "section" else near - max(800.0, margin)
        lo, hi = view.crop or (shown.u0 - margin, shown.u1 + margin)
        self.line = [tuple(c / 1000 for c in model.world((d[0] * u + lx * w, d[1] * u + ly * w))) for u in (lo, hi)]
        self.depth = (far - w) / 1000 + .05
        shift = model.origin[0] * d[0] + model.origin[1] * d[1]
        self.to = lambda u, v: ((u + shift) / 1000, v / 1000)                           # noqa: E731
        self.dirs = (1.0, 0.0), (0.0, 1.0)


def code(title: str) -> str:
    """Marker ID prefix from the documentation name: its initials, e.g. "Table Documentation" -> "TD"."""
    import re
    words = re.findall(r"[A-Za-z0-9]+", title)
    return ("".join(w[0] for w in words).upper() or "FDOC")[:5]


def _black_pen(ac, pen_set) -> int:
    """A black pen of the pen set the views use (P25003 sheets: black lines, black annotation); pen 1 when there is none."""
    pt = _attr(ac, "PenTable").get(pen_set)
    if pt:
        got = ac.api("GetPenTableAttributes", {"attributeIds": [{"attributeId": pt["attributeId"]}]})["attributes"][0]
        pens = [p.get("pen", p) for p in got.get("penTableAttribute", got).get("pens", [])]
        black = [p for p in pens if max(p["color"].values()) < .01]
        if black:
            return min(black, key=lambda p: (p.get("weight", 1), p["index"]))["index"]
    return 1


def _own_override(ac, pen_set):
    """FDOC's one override combination: the model as it is, with every line, marker and text in black.
    Colour only: each line keeps its own thickness."""
    rule = {"name": "FDOC - Black Lines", "ruleGroupName": "FDOC", "criterion": {"or": [{"all3DTypes": True}, {"all2DTypes": True}]},
            "style": {"lineMarkerTextPen": _black_pen(ac, pen_set), "overridePenColorAndThickness": False}}
    got = ac.call("GetGraphicOverrideRulesByName", {"graphicOverrideRules": [{"name": rule["name"], "ruleGroupName": "FDOC"}]})["graphicOverrideRules"][0]
    if "graphicOverrideRuleId" in got:
        rid = got["graphicOverrideRuleId"]
        ac.call("ModifyGraphicOverrideRules", {"graphicOverrideRules": [{"graphicOverrideRuleId": rid, "style": rule["style"]}]})
    else:
        rid = ac.call("CreateGraphicOverrideRules", {"graphicOverrideRules": [rule]})["graphicOverrideRuleIds"][0]
        rid = rid.get("graphicOverrideRuleId", rid)
    combos = {c["name"]: c for c in ac.call("GetGraphicOverrideCombinations", {})["graphicOverrideCombinations"]}
    ids = [{"graphicOverrideRuleId": rid}]
    if OWN_GO in combos:
        ac.call("ModifyGraphicOverrideCombinations", {"graphicOverrideCombinations": [{
            "graphicOverrideCombinationId": combos[OWN_GO]["graphicOverrideCombinationId"], "graphicOverrideRuleIds": ids}]})
    else:
        ac.call("CreateGraphicOverrideCombinations", {"graphicOverrideCombinations": [{"name": OWN_GO, "graphicOverrideRuleIds": ids}]})


def _shown(ac, name) -> set:
    """Indices of the layers a layer combination shows; empty when it is not there."""
    lc = _attr(ac, "LayerCombination").get(name)
    if not lc:
        return set()
    layers = {a["attributeId"]["guid"]: a["index"] for a in _attr(ac, "Layer").values()}
    got = ac.call("GetLayerCombinations", {"attributes": [{"attributeId": lc["attributeId"]}]})["layerCombinations"][0]
    got = got.get("layerCombination", got)
    return {layers.get(x["attributeId"]["guid"]) for x in got.get("layers", []) if not x.get("isHidden")} - {None}


def _use(ac, own):
    """Make `own` the current layer combination as it is now. Archicad does not refresh one that was changed while it is current
    (GAPS 30), so another one is made current in between."""
    other = next((a for a in _attr(ac, "LayerCombination").values() if a["attributeId"] != own["attributeId"]), None)
    for a in (other, own):
        if a:
            ac.call("ActivateLayerCombination", {"attributeId": a["attributeId"]})


def show_on_sheets(ac, manifest, report):
    """Every window of Archicad keeps its own layer combination, so a sheet made or refilled while FDOC's was current hides its
    own Drawings (GAPS 35). Such a sheet gets the combination of the set's other sheets, else one that shows the Drawings."""
    need = {d.get("layerIndex") for d in ac.details([{"elementId": {"guid": g}} for g in manifest.get("drawings", [])]) if "error" not in d} - {None}
    if not need:
        return
    combos, bad, good = _attr(ac, "LayerCombination"), [], None
    shows = {n: need <= _shown(ac, n) for n in combos}
    for g in manifest.get("layouts", []):
        ac.call("ChangeWindow", {"databaseId": {"guid": g}})
        now = ac.call("GetCurrentLayerCombination", {}).get("name")
        if shows.get(now):
            good = good or now
        else:
            bad.append(g)
    fit = [n for n in combos if shows[n]]
    good = good or next((n for n in fit if "layout" in n.lower()), fit[0] if fit else None)
    if bad and not good:
        report["failed"].append("no layer combination of this project shows the layer of the drawings: the sheets look empty until one does")
        return
    for g in bad:
        ac.call("ChangeWindow", {"databaseId": {"guid": g}})
        ac.call("ActivateLayerCombination", {"attributeId": combos[good]["attributeId"]})


def _own_layers(ac, model, names, extra=(), keep=()) -> dict[str, dict]:
    """FDOC's annotation goes on its own layers. FDOC's one layer combination shows them and the layers of every object
    FDOC documented (`keep`, what it showed before this run), nothing else."""
    want = [n for n in (names["dim_layer"], names["label_layer"], MARKERS) if n.startswith("FDOC - ")]
    layers = _attr(ac, "Layer")
    new = [n for n in dict.fromkeys(want) if n not in layers]
    if new:
        ac.call("CreateLayers", {"layerDataArray": [{"name": n, "isHidden": False, "isLocked": False, "isWireframe": False,
                                                     "intersectionGroupNr": 1} for n in new]})
        layers = _attr(ac, "Layer")
    if True:                                                  # also the working state of every run: all FDOC touches is visible
        show = set(keep) | {p.get("layer") for p in model.parts} | {layers[n]["index"] for n in (names["dim_layer"], names["label_layer"], MARKERS) if n in layers} | set(extra)
        ac.call("CreateLayerCombinations", {"overwriteExisting": True, "layerCombinationDataArray": [{"name": names["working_lc"], "layers": [
            {"attributeId": a["attributeId"], "isHidden": a["index"] not in show, "isLocked": False, "isWireframe": False,
             "intersectionGroupNr": 1} for a in layers.values()]}]})
    return layers


def _view_element(ac, fr, view, ref, record, st=None, marker_layer=None, busy=(), near=0.0):
    """The Section or Elevation marker on the plan, and its window."""
    ac.call("ChangeWindow", {"windowType": "FloorPlan"})       # markers can only be made from the plan
    kind = "Section" if view.kind == "section" else "Elevation"
    before = {x["databaseId"]["guid"] for x in ac.call("GetDatabases", {"types": [kind]})["databases"]}
    (a, b) = fr.line
    res = ac.call(f"Create{kind}s", {f"{kind.lower()}sData": [{
        "startCoordinate": {"x": a[0], "y": a[1]}, "endCoordinate": {"x": b[0], "y": b[1]}, "depth": fr.depth,
        "name": view.name, "id": ref, "floorIndex": 0,
        "details": {"useElementPens": True, "storyHandleAppearance": "None", "horizontalRange": "Limited",
                    "useUncutSurfaceFill": True,                    # the model as it is: its own surfaces
                    "markerSize": 2.0, "textSize": 2.0}}]})          # small markers on the plan
    el = [e["elementId"] for e in res["elements"] if "elementId" in e]
    if not el:
        raise TapirError(f"{view.name}: {kind} not made: {json.dumps(res)[:300]}")
    record["elements"] += [x["guid"] for x in el]
    # One head, at the end with less of the plan's own annotation around it, and only short stubs of the line.
    # Archicad keeps "no middle line" only once the line is no longer continuous, so two calls (test.pln, 2026-12-21).
    crowd = [sum(math.dist(p, q) < near for q in busy) for p in (a, b)]
    at_end = crowd[0] > crowd[1]
    for details in ({"continuous": False, "showMarkerAtBeginning": not at_end, "showMarkerAtEnd": at_end}, {"showLineAtMiddle": False}):
        ac.call("SetSectionsAndElevationsDetails", {"elementsWithDetails": [{"elementId": x, "details": details} for x in el]})
    db = [x for x in ac.call("GetDatabases", {"types": [kind]})["databases"] if x["databaseId"]["guid"] not in before]
    if len(db) != 1:
        raise TapirError(f"{view.name}: expected one new {kind} window, found {len(db)}")
    return el, db[0]["databaseId"], f"{kind}Item"


def _saved_view(ac, source_pick, title, names, scale, zoom, record, folder=FOLDER):
    """A saved view in the FDOC folder with every setting named: nothing on Custom."""
    tree = _tree(ac, "ViewMap")
    shelf = next((n for n in tree if n.get("name") == folder and n.get("type") == "FolderItem"), None)
    if not shelf:
        ac.api("CreateViewMapFolder", {"folderParameters": {"name": folder}})
        shelf = next(n for n in _tree(ac, "ViewMap") if n.get("name") == folder and n.get("type") == "FolderItem")
    src = next(n for n in _tree(ac, "ProjectMap") if source_pick(n))
    old = {n["navigatorItemId"]["guid"] for n in _tree(ac, "ViewMap") if n.get("name") == title}
    ac.call("CreateViewsInViewMap", {"viewsData": [{"navigatorItemId": src["navigatorItemId"],
                                                     "parentNavigatorItemId": shelf["navigatorItemId"], "name": title}]})
    saved = next(n for n in _tree(ac, "ViewMap") if n.get("name") == title and n["navigatorItemId"]["guid"] not in old)
    record["saved_view"] = saved["navigatorItemId"]["guid"]
    got = ac.call("SetViewSettings", {"navigatorItemIdsWithViewSettings": [{"navigatorItemId": saved["navigatorItemId"], "viewSettings": {
        "modelViewOptions": names["mvo"], "layerCombination": names["layer_combination"],
        "dimensionStyle": names["units"], "penSetName": names["pen_set"],
        "graphicOverrideCombination": names["graphic_override"], "drawingScale": scale,
        "structureDisplay": "EntireStructure", "zoom": zoom, "ignoreSavedZoom": False,   # else Archicad opens it fitted to the model
        "saveFlags": {"zoom": True, "displayOptions": True, "layers": True, "drawingScale": True,
                      "dimensions": True, "penSet": True, "structureDisplay": True}}}]})
    bad = [r for r in got.get("executionResults", []) if not r.get("success")]
    if bad:
        raise TapirError(f"{title}: view settings refused: {bad}")
    return saved["navigatorItemId"]


def _dimensions(ac, fr, shown, drawing, st, record, report, name):
    s, (hx, hy), (vx, vy) = drawing.scale, *fr.dirs
    dims, want = [], []
    for way, off, at in drawing.chains:
        if way == "h":
            v = shown.v0 + off * s
            pts, d = [fr.to(u, v) for u in at], {"x": hx, "y": hy}
        else:
            u = shown.u0 + off * s
            pts, d = [fr.to(u, v) for v in at], {"x": vx, "y": vy}
        dims.append({**st, "referencePoint": {"x": pts[0][0], "y": pts[0][1]}, "direction": d,
                     "witnessPoints": [{"coordinate": {"x": x, "y": y}} for x, y in pts]})
        want.append([b - a for a, b in zip(at, at[1:])])
    if fr.kind != "plan":
        for px, py in drawing.levels:
            x, y = fr.to(shown.u0 + px * s, shown.v0 + py * s)
            p = {"x": x, "y": y}
            dims.append({**st, "appearance": "Elevation", "elevationOrigin": "ProjectZero",
                         "elevationMarker": {"arrowFilled": True, "arrowUp": False, "plusSign": False},
                         "referencePoint": p, "direction": {"x": 0, "y": 1}, "witnessPoints": [{"coordinate": p}]})
            want.append([y * 1000])
    if not dims:
        return
    report.setdefault("chains", {})[name] = len(dims)
    out = ac.call("CreateAssociativeDimensions", {"dimensionsData": dims})["elements"]
    ok = []
    for i, r in enumerate(out):
        if "elementId" in r:
            ok.append((i, r))
            record["elements"].append(r["elementId"]["guid"])
        else:
            report["failed"].append(f"{name}, dimension {i}: {str(r.get('error'))[:160]}")
    report["dimensions"] += len(ok)
    if ok:                                                    # every value read back and compared with the model
        data = ac.call("GetDimensionData", {"elements": [r for _, r in ok]})["dimensionsData"]
        for (i, _), dd in zip(ok, data):
            got = [w["dimensionValue"] * 1000 for w in dd.get("witnessPoints", [])]
            if dims[i].get("appearance") != "Elevation":
                got = got[1:]
            if len(got) != len(want[i]) or any(abs(g - w) > .5 for g, w in zip(got, want[i])):
                report["wrong"].append({"view": name, "shown": [round(g, 1) for g in got], "model": [round(w, 1) for w in want[i]]})


def _curves(ac, fr, shown, drawing, st, layer, record, report, name):
    """Radius and angle dimensions with Archicad's own tools, read back and compared with the model.
    A Radial Dimension measures only an Arc, a Circle or a curved Wall (GAPS 16): a rounded furniture edge is none of
    these, so FDOC traces a 2D Arc on the edge, on its dimension layer, and links the Radial Dimension to that Arc."""
    s = drawing.scale
    paper = lambda p: fr.to(shown.u0 + p[0] * s, shown.v0 + p[1] * s)                       # noqa: E731
    pen = {k: st[k] for k in ("textHeight", "textPen") if k in st}
    if drawing.radii:
        arcs, wanted = [], []
        for part, c, r, text, angles, tip, end in drawing.radii:
            o, t = fr.to(*c), paper(tip)
            mid = math.atan2(t[1] - o[1], t[0] - o[0])
            around = sorted(((math.atan2(*reversed([q - p for q, p in zip(fr.to(c[0] + r * math.cos(a), c[1] + r * math.sin(a)), o)]))
                              - mid + math.pi) % (2 * math.pi) - math.pi) for a in angles)
            arcs.append({"origin": {"x": o[0], "y": o[1]}, "radius": r / 1000, "layerIndex": layer, "linePenIndex": st.get("linePen", 1),
                         "begAngle": mid + min(around[0], -.05), "endAngle": mid + max(around[-1], .05)})
            n = text.split("x R")[0] + "x R" if "x R" in text else "R"
            wanted.append((paper(end), n, r, text))
        made = ac.call("CreateArcs", {"arcsData": arcs})["elements"]
        dims = []
        for m, (e, prefix, r, text) in zip(made, wanted):
            if "elementId" not in m:
                report["failed"].append(f"{name}, {text}: no Arc to measure: {str(m.get('error'))[:120]}")
                continue
            record["elements"].append(m["elementId"]["guid"])
            dims.append((m["elementId"], {"elementId": m["elementId"], "dimensionLineEnd": {"x": e[0], "y": e[1]}, "layerIndex": layer,
                                          "prefix": prefix, "showOrigin": False, "linePen": st.get("linePen", 1), "marker": st.get("marker"), **pen}, r, text))
        if dims:
            out = ac.call("CreateRadialDimensions", {"radialDimensionsData": [d for _, d, _, _ in dims]})["elements"]
            ok = [(r, text, o) for (_, _, r, text), o in zip(dims, out) if "elementId" in o]
            for (_, _, _, text), o in zip(dims, out):
                if "elementId" not in o:
                    report["failed"].append(f"{name}, {text}: {str(o.get('error'))[:160]}")
            record["elements"] += [o["elementId"]["guid"] for _, _, o in ok]
            report["dimensions"] += len(ok)
            got = ac.call("GetDetailsOfElements", {"elements": [o for _, _, o in ok]})["detailsOfElements"] if ok else []
            for (r, text, _), g in zip(ok, got):
                rad = (g.get("details") or {}).get("radius")
                if rad is None or abs(rad * 1000 - r) > .5:
                    report["wrong"].append({"view": name, "shown": text, "model": round(r, 1), "read": rad})
    if drawing.angles:
        dims, want = [], []
        for p, r_deg, e_deg, R, text in drawing.angles:
            q = lambda deg, L: paper((p[0] + L * math.cos(math.radians(deg)), p[1] + L * math.sin(math.radians(deg))))  # noqa: E731
            a = paper(p)
            dims.append({"firstLine": {"begCoordinate": {"x": a[0], "y": a[1]}, "endCoordinate": dict(zip("xy", q(r_deg, R))) },
                         "secondLine": {"begCoordinate": {"x": a[0], "y": a[1]}, "endCoordinate": dict(zip("xy", q(e_deg, R)))},
                         "arcPosition": dict(zip("xy", q((r_deg + e_deg) / 2, R))), "smallArc": True, "layerIndex": layer,
                         "pen": st.get("linePen", 1), "marker": st.get("marker"), **pen})
            want.append(abs((e_deg - r_deg + 180) % 360 - 180))
        out = ac.call("CreateAngleDimensions", {"angleDimensionsData": dims})["elements"]
        ok = [(w, o) for w, o in zip(want, out) if "elementId" in o]
        report["failed"] += [f"{name}, angle {i}: {str(o.get('error'))[:160]}" for i, o in enumerate(out) if "elementId" not in o]
        record["elements"] += [o["elementId"]["guid"] for _, o in ok]
        report["dimensions"] += len(ok)
        got = ac.call("GetDetailsOfElements", {"elements": [o for _, o in ok]})["detailsOfElements"] if ok else []
        for (w, _), g in zip(ok, got):
            d = g.get("details") or {}
            v = next((d[k] for k in ("angle", "measuredAngle", "value") if isinstance(d.get(k), (int, float))), None)
            if v is not None and abs(math.degrees(v) - w) > .5 and abs(v - w) > .5:
                report["wrong"].append({"view": name, "shown": round(w, 1), "read": v})


def _labels(ac, fr, shown, drawing, st, model, record, report, name):
    """The preview's labels as Archicad Labels: plain text the user edits later, tied to their part where Archicad
    allows it, on FDOC's label layer (the Label tool default during the run). P25003: uppercase Arial, a dot on the
    part and a straight leader, no frame."""
    if not drawing.labels:
        return
    s = drawing.scale
    paper = lambda p: dict(zip("xy", fr.to(shown.u0 + p[0] * s, shown.v0 + p[1] * s)))       # noqa: E731
    pen = st.get("textPen", 1)
    data = []
    for lab in drawing.labels:
        lead = "dot" in lab
        right = not lead or lab["end"][0] >= lab["dot"][0]
        one = {"labelClass": "Text", "textWay": "Horizontal",   # always level, never along the part
               "text": lab["text"], "parentElementId": {"guid": model.parts[lab["part"]]["guid"]},
               "style": {"fontName": st.get("textStyle", {}).get("fontName", "Arial Narrow"), "height": st.get("textHeight", 2.8),   # as the preview
                         "penIndex": pen,
                         **({"anchor": "LeftMiddle" if right else "RightMiddle"} if lead else {})},   # no leader: Archicad places it
               "leaderLine": {"hasLeaderLine": lead, "framed": False}}
        if lead:
            one["leaderLine"].update({"penIndex": pen, "leaderShape": "Segmented", "anchorPoint": "Middle",
                                      "arrowType": "FullCircle", "arrowVisible": True, "arrowPenIndex": pen, "arrowSize": 1.0})
            end = lab["end"]
            one.update({"begCoordinate": paper(lab["dot"]), "midCoordinate": paper(lab.get("mid") or
                        ((lab["dot"][0] + end[0]) / 2, (lab["dot"][1] + end[1]) / 2)), "endCoordinate": paper(end)})
        else:
            one.update({"begCoordinate": paper(lab["at"]), "endCoordinate": paper(lab["at"])})
        data.append(one)
    out = ac.call("CreateLabels", {"labelsData": data})["elements"]
    again = [i for i, o in enumerate(out) if "elementId" not in o]
    if again:                                                 # a part Archicad will not tie a label to in this view
        for i, o in zip(again, ac.call("CreateLabels", {"labelsData": [{k: v for k, v in data[i].items() if k != "parentElementId"}
                                                                       for i in again]})["elements"]):
            out[i] = o
    for lab, o in zip(drawing.labels, out):
        if "elementId" in o:
            record["elements"].append(o["elementId"]["guid"])
            report["labels"] = report.get("labels", 0) + 1
        else:
            report["failed"].append(f"{name}, label {lab['text']!r}: {str(o.get('error'))[:140]}")


def _window(fr, shown, drawing):
    """The part of the view's window the drawing needs, in metres: object plus dimensions."""
    s = drawing.scale
    x0, y0, x1, y1 = drawing.extent
    a = fr.to(shown.u0 + x0 * s, shown.v0 + y0 * s)
    b = fr.to(shown.u0 + x1 * s, shown.v0 + y1 * s)
    return min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])


def _manifest_path(project: str, model, title="") -> Path:
    key = hashlib.sha1((title + "|" + "".join(sorted(p["guid"] for p in model.parts))).encode()).hexdigest()[:10]
    return MANIFESTS / f"{project}-{key}.json"


def _same_object(project: str, model, title="") -> list[Path]:
    """Records of earlier runs on this object. The selection can gain or lose a part between runs (a group, a click),
    so a record counts as the same object when most of its parts are still selected, or most selected parts were in it."""
    now, out = {p["guid"] for p in model.parts}, []
    for f in MANIFESTS.glob(f"{project}-*.json"):
        try:
            m = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if m.get("title", "") != title:                       # another named set of this object: never touched
            continue
        was = set(m.get("object", []))
        if was and len(was & now) >= .5 * min(len(was), len(now)):
            out.append(f)
    return out


def layout_label(title, project):
    return title if title.upper().startswith("FDOC") else f"FDOC {title}" if title else f"{project} FDOC"


def layouts_only(ac: Tapir, model, project: str, title: str, master: dict, area, others=(), tell=lambda t, p=None: None,
                 names: dict | None = None, pages=None, arrangement=None, titles=None) -> dict:
    """Make layouts of the views already in the View Map, without drawing again, on `pages` (the user's arrangement from the
    window; None = automatic by kind). `arrangement` is saved in the manifest. Uses the record of the last draw.
    `names`: the dimension and label layer names, as for draw_all. Archicad cannot delete an element on a hidden layer
    (GAPS 18), so for a moment FDOC's layer combination also shows the layers of its own old Drawings."""
    title = title.strip()
    path = _manifest_path(project, model, title)
    if not path.exists():
        found = _same_object(project, model, title)
        if not found:
            raise TapirError("Nothing has been drawn for this object yet")
        path = max(found, key=lambda f: f.stat().st_mtime)
    manifest = json.loads(path.read_text("utf-8"))
    report = {"failed": [], "sheets": 0, "placed": 0, "manifest": str(path)}
    names = {"dim_layer": "FDOC - Dimensions", "label_layer": "FDOC - Labels", **(names or {}), "working_lc": OWN_LC}
    keep = _shown(ac, OWN_LC)
    was = ac.call("GetCurrentLayerCombination", {}).get("layerCombinationId")
    own = None
    gone = [{"elementId": {"guid": g}} for g in manifest.get("drawings", [])]
    if gone:
        hid = {d.get("layerIndex") for d in ac.details(gone) if "error" not in d}
        _own_layers(ac, model, names, hid - {None}, keep)
        own = _attr(ac, "LayerCombination").get(OWN_LC)
        if own:
            _use(ac, own)
    try:
        sh.make_layouts(ac, manifest, master, area, layout_label(title, project), report, tell, others, pages,
                        lambda: path.write_text(json.dumps(manifest, indent=1), "utf-8"), titles)
        if arrangement:
            manifest["arrangement"] = arrangement
    finally:
        path.write_text(json.dumps(manifest, indent=1), "utf-8")
        if own:
            _own_layers(ac, model, names, keep=keep)
            _use(ac, own)
        if was:
            ac.call("ActivateLayerCombination", {"attributeId": was})
    show_on_sheets(ac, manifest, report)
    return report


def _record(model, project, title) -> tuple[Path, dict]:
    title = title.strip()
    path = _manifest_path(project, model, title)
    if not path.exists():
        found = _same_object(project, model, title)
        if not found:
            raise TapirError("Nothing has been drawn for this object yet")
        path = max(found, key=lambda f: f.stat().st_mtime)
    return path, json.loads(path.read_text("utf-8"))


def planned(model, todo) -> list[dict]:
    """The views as sheets.views_of gives them, before anything is drawn: the same windows and scales the draw will record."""
    recs = {}
    for view, shown, drawing in todo:
        recs[view.name] = {"name": view.name, "kind": view.kind, "scale": drawing.scale, "saved_view": "-", "window": _window(Frame(model, view, shown), shown, drawing),
                           "floor_v": None if view.kind == "plan" else shown.v0 / 1000}
    return sh.views_of({"views": recs})


def layout_state(model, project: str, title: str):
    """(views, saved arrangement or None) for the layout window, from the record of the last draw. Raises sheets.OLDER's
    message for a record made before scale and window were kept."""
    _, m = _record(model, project, title)
    return sh.views_of(m), m.get("arrangement")


def undo_ifc(ac: Tapir, model, project: str, title: str) -> dict:
    """Put back the classifications FDOC changed for this set. Returns {"restored": n, "failed": {guid: reason}}."""
    path, m = _record(model, project, title)
    rec = m.get("ifc") or {}
    n = len(rec.get("old", {}))
    bad = ifcset.undo(ac, rec) if n else {}
    m["ifc"] = {**rec, "old": {g: rec["old"][g] for g in bad}}
    path.write_text(json.dumps(m, indent=1), "utf-8")
    return {"restored": n - len(bad), "failed": bad}


def has_ifc_record(model, project: str, title: str) -> int:
    try:
        return len(_record(model, project, title)[1].get("ifc", {}).get("old", {}))
    except (TapirError, OSError, ValueError):
        return 0


def drawn_for(model, project: str, title: str) -> bool:
    """Is there a record of a draw of this object under this title? (Layouts can be made from it.)"""
    return bool(_same_object(project, model, title.strip())) or _manifest_path(project, model, title.strip()).exists()


def _isos(ac, model, todo, isos, title, letters, st, names, manifest, report, save, tell):
    """The isometric 3D Documents, annotated with the overall sizes and the Front view's labels."""
    from . import iso
    old = manifest.get("documents3d", [])
    dbs = ac.call("GetDatabases", {"types": ["DocumentFrom3D"]})["databases"]
    there, taken = {d["databaseId"]["guid"] for d in dbs}, {d.get("referenceId") for d in dbs}
    report["delete_by_hand"] = [f"{d['ref']} {d['name']}" for d in old if d["db"] in there]   # no API deletes one (GAPS 17)
    manifest["documents3d"] = [d for d in old if d["db"] in there]
    if not iso.surfer(ac):
        report["failed"].append("isometric views skipped: Dialog Surfer is not loaded in Archicad")
        return
    front = next((d for v, _, d in todo if v.name == "Front"), None) or next((d for v, _, d in todo if v.kind == "elevation"), None)
    labels = [(lab["part"], lab["text"]) for lab in (front.labels if front else [])]
    scale = front.scale if front else todo[0][2].scale
    for j, (name, az) in enumerate(isos):
        tell(f"Drawing {name} ({j + 1} of {len(isos)})...", .9 + .05 * j / len(isos))
        rec = manifest["views"][name] = {"kind": "iso", "elements": []}
        ref = f"{code(title)}-{next(letters)}" if title else f"FDOC {next(letters)}"
        while ref in taken:                                   # an old 3D Document that could not be deleted keeps its ID
            ref = f"{code(title)}-{next(letters)}" if title else f"FDOC {next(letters)}"
        doc = iso.make_document(ac, manifest["object"], math.degrees(model.angle) + az, ref, name)
        manifest["documents3d"].append({"ref": ref, "name": name, "db": doc["databaseId"]["guid"]})
        save()
        ac.call("ChangeWindow", {"databaseId": doc["databaseId"]})
        win = iso.annotate(ac, model, iso.Projection(model, doc["matrix"]), st, labels, scale, rec, report, name)
        rec.update(name=name, scale=scale, window=[round(c, 4) for c in win])
        pad = .1 * max(win[2] - win[0], win[3] - win[1])
        zoom = {"xMin": win[0] - pad, "yMin": win[1] - pad, "xMax": win[2] + pad, "yMax": win[3] + pad}
        _saved_view(ac, lambda n: n.get("navigatorItemId", {}).get("guid") == doc["navigatorItemId"]["guid"],
                    name, names, scale, zoom, rec, title or FOLDER)
        save()
        report["views"] += 1


def draw_all(ac: Tapir, model, todo, names: dict, st: dict, project: str, tell=lambda t, p=None: None, layouts=False,
             title: str = "", isos=(), ifc=None) -> dict:
    """todo: [(view, shown, drawing)]. The views and their saved views; the caller opens the layout window after it when
    `layouts` is true (only used to say so in the report). `ifc` = (choice, guids): first classify those elements as
    `choice` (fdoc/ifcset.py), the old classification goes into the manifest under "ifc" so it can be undone.
    `title` names the set: its View Map folder, its marker IDs and its layer combination. A new title makes a new set
    and leaves the older ones alone; the same title on the same object replaces its own set.
    `isos`: [(name, azimuth from the object's front)], isometric 3D Documents made with Dialog Surfer (fdoc/iso.py).
    Returns a report; the manifest is saved after every step."""
    title = title.strip()
    # FDOC's views always use its own layer combination and override (one each per project), whatever the window held
    names = {**names, "working_lc": OWN_LC, "layer_combination": OWN_LC, "graphic_override": OWN_GO}
    keep = _shown(ac, OWN_LC)                                 # the objects documented before stay shown
    t0, path = time.time(), _manifest_path(project, model, title)
    path.parent.mkdir(parents=True, exist_ok=True)
    earlier = _same_object(project, model, title)
    manifest = {"project": project, "title": title, "views": {}, "drawings": [], "layouts": []}
    for f in earlier:                                         # all of them: one run must not leave another's views behind
        m = json.loads(f.read_text("utf-8"))
        for k in ("drawings", "layouts", "old_layouts", "leftover", "documents3d"):
            manifest.setdefault(k, []).extend(m.get(k, []))
        for k in ("layout_master", "arrangement"):
            if m.get(k):
                manifest[k] = m[k]
        if m.get("ifc"):                                      # the oldest record of each element wins: that is what it was before FDOC
            now = manifest.setdefault("ifc", {"choice": m["ifc"].get("choice"), "system": m["ifc"].get("system"), "old": {}})
            now["old"] = {**m["ifc"].get("old", {}), **now["old"]}
        for n, v in m.get("views", {}).items():
            manifest["views"][f"{f.stem}/{n}"] = v
    manifest["object"] = [p["guid"] for p in model.parts]
    had_sheets = bool(manifest["drawings"])
    report = {"views": 0, "dimensions": 0, "failed": [], "wrong": [], "sheets": 0, "manifest": str(path)}
    # Archicad treats an element on a hidden layer as locked: it can neither delete it nor move it to another layer.
    # So a run works in FDOC's own layer combination, places markers straight on FDOC's marker layer, and puts back
    # the user's layer combination and tool defaults at the end.
    if ifc and ifc[1]:
        tell("Setting the IFC type...", .01)
        got = ifcset.convert(ac, ifc[1], ifc[0])
        rec = manifest.setdefault("ifc", {"choice": ifc[0], "system": got["system"], "old": {}})
        rec.update(choice=ifc[0], system=got["system"] or rec.get("system"))
        rec["old"] = {**got["old"], **rec["old"]}
        report["ifc_changed"] = got["changed"]
        for why in dict.fromkeys(got["failed"].values()):
            n = sum(1 for w in got["failed"].values() if w == why)
            report["failed"].append(f"IFC type: {n} element{'s' * (n != 1)} not changed: {why}")
        path.write_text(json.dumps(manifest, indent=1), "utf-8")
    layers = _own_layers(ac, model, names, keep=keep)
    if names["dim_layer"] not in layers:
        raise TapirError(f"the layer {names['dim_layer']!r} is not in this project")
    _own_override(ac, names["pen_set"])
    ac.call("ChangeWindow", {"windowType": "FloorPlan", "storyIndex": 0})
    was_lc = ac.call("GetCurrentLayerCombination", {}).get("layerCombinationId")
    own = _attr(ac, "LayerCombination").get(names["working_lc"])
    if own:
        _use(ac, own)
    kinds = ["CutPlane", "Elevation", "Label"]
    was_def = [d for d in ac.call("GetLayerOfElementDefaults", {"elementTypes": kinds})["layersOfElementDefaults"] if "layerId" in d]
    own_def = {"CutPlane": MARKERS, "Elevation": MARKERS, "Label": names["label_layer"]}
    ac.call("SetLayerOfElementDefaults", {"layersOfElementDefaults": [
        {"elementType": k, "layerId": layers[n]["attributeId"]} for k, n in own_def.items() if n in layers]})

    def put_back():
        ac.call("ChangeWindow", {"windowType": "FloorPlan", "storyIndex": 0})
        if was_def:
            ac.call("SetLayerOfElementDefaults", {"layersOfElementDefaults": [
                {"elementType": d["elementType"], "layerId": d["layerId"]} for d in was_def]})
        if was_lc:
            ac.call("ActivateLayerCombination", {"attributeId": was_lc})
    gone = manifest.get("drawings", []) + manifest.get("leftover", []) + [g for v in manifest.get("views", {}).values() for g in v.get("elements", [])]
    manifest["leftover"] = []                                 # what fails to go stays here, for the next run
    # never DeleteNavigatorItems on a saved view and then its marker: that crashed Archicad 30 (GAPS 12)
    if gone:                                                  # only what the last run made, a kind at a time (GAPS 12)
        tell("Removing what FDOC drew last time...", .03)
        have = {d["elementId"]["guid"]: d.get("type") for d in
                [{"elementId": {"guid": g}, **x} for g, x in zip(gone, ac.call("GetDetailsOfElements", {
                    "elements": [{"elementId": {"guid": g}} for g in gone]})["detailsOfElements"])] if "error" not in d}
        hid = {x.get("layerIndex") for x in ac.call("GetDetailsOfElements", {"elements": [{"elementId": {"guid": g}} for g in have]})["detailsOfElements"]}
        _own_layers(ac, model, names, hid, keep)                    # for a moment also the layers of what goes
        _use(ac, own)
        # a kind at a time, the content of a view before its marker: one call that mixed markers with the radial
        # dimensions and arcs inside their views failed whole (test.pln, 2026-12-21)
        dims, done = ("Dimension", "RadialDimension", "AngleDimension", "LevelDimension", "Label"), ("Drawing", "Dimension", "RadialDimension", "Label",
                                                                                           "AngleDimension", "LevelDimension", "Arc")
        for kinds in (("Drawing",), dims, ("Arc",), None):
            some = [g for g, t in have.items() if (t in kinds if kinds else t not in done)]
            if some:
                ids = [{"elementId": {"guid": g}} for g in some]
                _use(ac, own)                                 # deleting Drawings switches back to the user's combination (GAPS 30)
                ac.call("UnlockElements", {"elements": ids})          # Archicad locks new markers
                res = ac.call("DeleteElements", {"elements": ids}).get("executionResults", [])
                stuck = [(g, r) for g, r in zip(some, res) if not r.get("success")]
                manifest["leftover"] += [g for g, _ in stuck]
                report["failed"] += [f"not removed from the last run: {g[:8]}: {r.get('error', {}).get('message', '')[:120]}" for g, r in stuck]
                time.sleep(1)
        _own_layers(ac, model, names, keep=keep)
        _use(ac, own)
    left = {n["navigatorItemId"]["guid"] for n in _tree(ac, "ViewMap")}
    plans = [{"navigatorItemId": {"guid": v["saved_view"]}} for v in manifest.get("views", {}).values()
             if v.get("saved_view") in left]
    if plans:                                                 # after the markers (GAPS 12): a plan has none, and a marker
        # does not always take its saved view along (test.pln, AC30, 2026-12-21)
        try:
            ac.call("DeleteNavigatorItems", {"navigatorItemIds": plans})
        except TapirError:
            pass
    manifest["views"], manifest["drawings"] = {}, []
    save = lambda: path.write_text(json.dumps(manifest, indent=1), "utf-8")                    # noqa: E731
    save()
    for f in earlier:
        if f != path:
            f.unlink()
    look_ = {**st, "layerIndex": layers[names["dim_layer"]]["index"]}
    abc = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"                         # A..Z, AA..ZZ: old 3D Documents cannot be deleted and keep their IDs
    letters = iter([*abc, *(x + y for x in abc for y in abc)])
    clear = 150.0                                             # section and elevation lines reach past the plan's annotation
    busy, near = [], 0.0
    for view, shown, drawing in todo:
        if view.kind == "plan":
            x0, y0, x1, y1 = drawing.extent
            W, H = drawing.size
            clear = max(clear, (max(-x0, -y0, x1 - W, y1 - H, 0) + 8) * drawing.scale)
            pf = Frame(model, view, shown)                    # where the plan's own texts are, in metres
            busy = [pf.to(shown.u0 + t.x * drawing.scale, shown.v0 + t.y * drawing.scale) for t in drawing.texts]
            near = 12 * drawing.scale / 1000
    try:
        for i, (view, shown, drawing) in enumerate(todo):
            tell(f"Drawing {view.name} ({i + 1} of {len(todo)})...", .05 + .9 * i / max(len(todo), 1))
            rec = manifest["views"][view.name] = {"kind": view.kind, "elements": []}
            fr = Frame(model, view, shown, clear)
            win = _window(fr, shown, drawing)
            pad = .1 * max(win[2] - win[0], win[3] - win[1])
            zoom = {"xMin": win[0] - pad, "yMin": win[1] - pad, "xMax": win[2] + pad, "yMax": win[3] + pad}
            ref = f"{code(title)}-{next(letters)}" if title else f"FDOC {next(letters)}"
            if view.kind == "plan":
                story = view.story if view.story is not None else 0
                ac.call("ChangeWindow", {"windowType": "FloorPlan", "storyIndex": story})
                prefix = f"{story}."
                saved = _saved_view(ac, lambda n: n.get("type") == "StoryItem" and n.get("prefix") == prefix,
                                    f"{ref} {view.name}", names, drawing.scale, zoom, rec, title or FOLDER)
                ac.call("ChangeWindow", {"windowType": "FloorPlan", "storyIndex": story})
            else:
                had = {n["navigatorItemId"]["guid"] for n in _tree(ac, "ProjectMap") if "navigatorItemId" in n}
                el, db, item = _view_element(ac, fr, view, ref, rec, st, layers.get(MARKERS, {}).get("index"), busy, near)
                save()
                # only the marker made just now: an older one with the same ID (one that would not delete) must not get
                # the saved view, or deleting it later takes the new view along (test.pln, 2026-12-21)
                saved = _saved_view(ac, lambda n: n.get("type") == item and n.get("prefix") == ref
                                    and n.get("navigatorItemId", {}).get("guid") not in had,
                                    view.name, names, drawing.scale, zoom, rec, title or FOLDER)   # Archicad shows the marker ID before it
                ac.call("ChangeWindow", {"databaseId": db})
            save()
            _dimensions(ac, fr, shown, drawing, look_, rec, report, view.name)
            _curves(ac, fr, shown, drawing, st, look_["layerIndex"], rec, report, view.name)
            if view.kind != "plan":                           # the plan has no labels
                _labels(ac, fr, shown, drawing, st, model, rec, report, view.name)
            save()
            report["views"] += 1
            rec.update(name=view.name, scale=drawing.scale, window=[round(c, 4) for c in win],
                       floor_v=None if view.kind == "plan" else round(shown.v0 / 1000, 4))     # what layouts need, to be made later
        if isos:
            _isos(ac, model, todo, isos, title, letters, look_, names, manifest, report, save, tell)
        save()
        if had_sheets and not layouts:                        # a redraw replaces the views, and their Drawings go with them
            report["failed"].append("the layouts made earlier are empty now: click Layout preview to fill them again")
    finally:
        save()
        put_back()
    report["seconds"] = round(time.time() - t0, 1)
    return report
