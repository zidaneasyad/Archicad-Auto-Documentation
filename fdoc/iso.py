"""Isometric 3D Documents of the object from its four top corners, annotated like the other views.

Archicad has no API that makes a 3D Document showing only some elements, so this uses Dialog Surfer
(own add-on, `10 Tools/Archicad Dialog Hook`): it fills and confirms Archicad's own "New 3D Document" dialog from
inside Archicad. Recipe (test.pln, AC30, 2026-12-21):
    select the object again (a window change drops the selection) -> Set3DProjectionSettings Isometric at the corner's
    azimuth -> menu "Show Selection/Marquee" (with nothing selected it shows the whole model) -> arm Dialog Surfer
    -> menu "New 3D Document..." -> the dialog is filled and confirmed about 0.4 s after it opens.
The 3D Document keeps the projection as a 3x4 matrix (Get3DDocumentSettings); its 2D window shows model point p at
(row0 . p + t0, row1 . p + t1). Archicad's isometric keeps the three axes at full length, so a dimension along a
projected axis reads the true length, and every one is read back and compared with the model.
Known gap: no API deletes a 3D Document (DeleteNavigatorItems refuses DocumentFrom3DItem); the report lists the old ones.
"""
from __future__ import annotations

import math
import os
import time

from .tapir import Tapir, TapirError

# corner name, azimuth relative to the object's front (the front faces -y in the object's own frame).
# An isometric at azimuth a looks from a + 45 degrees: 270 -> from the front right, 180 -> front left.
CORNERS = (("Iso front left", 180.0), ("Iso front right", 270.0), ("Iso back right", 0.0), ("Iso back left", 90.0))
SHOW_SELECTION = ("1807-0x00000000-0x00000000", "Show Selection/Marquee", "04 View")
FIT_IN_WINDOW = ("2568-0x00000000-0x00000000", "Fit in Window", "04 View")
NEW_3D_DOCUMENT = ("19461-0x00000000-0x00000000", "New 3D Document...", "06 Document")
DIALOG = "New 3D Document"
REF_ITEM, NAME_ITEM = 4, 6                                  # the dialog's reference ID and name fields (AC30 INT)


def _log() -> str:
    return os.path.join(os.environ.get("TEMP", "."), "DialogSurfer.log")


def surfer_loaded() -> bool:
    """Dialog Surfer writes 'loaded' and 'unloaded' lines to its log: the last one tells whether it is in Archicad now."""
    try:
        with open(_log(), encoding="utf-8-sig", errors="replace") as f:
            last = [ln for ln in f if "---- Dialog Surfer" in ln]
    except OSError:
        return False
    return bool(last) and last[-1].rstrip().endswith("loaded") and not last[-1].rstrip().endswith("unloaded")


def surfer(ac: Tapir) -> str | None:
    """How to reach Dialog Surfer: "json" (0.2 and later answer DialogSurfer.GetVersion on Archicad's port), "arm" (the
    first probe build, only the arm file), or None when it is not loaded."""
    r = _addon(ac, "DialogSurfer", "GetVersion", timeout=10)
    if r.get("succeeded") and (r.get("result") or {}).get("addOnCommandResponse", {}).get("succeeded") is not False:
        return "json"
    return "arm" if surfer_loaded() else None


def _addon(ac: Tapir, ns: str, cmd: str, params=None, timeout=30) -> dict:
    return ac._raw(ac.port, {"command": "API.ExecuteAddOnCommand", "parameters": {
        "addOnCommandId": {"commandNamespace": ns, "commandName": cmd}, "addOnCommandParameters": params or {}}}, timeout)


def _post(ac: Tapir, command) -> None:
    """A menu command, through the official Archicad MCP add-on (answers on Tapir's port as MCP.<tool>)."""
    cid, name, cat = command
    r = _addon(ac, "MCP", "execute_app_command", {"command_id": cid, "command_name": name, "command_category": cat})
    out = (r.get("result") or {}).get("addOnCommandResponse", {}).get("structuredContent", {})
    if not r.get("succeeded") or not out.get("success"):
        raise TapirError(f"menu {name!r} refused: {r.get('error') or out.get('error_message')}")


def _blocked(ac: Tapir) -> bool:
    return not ac._raw(ac.port, {"command": "API.GetProductInfo"}, 10).get("succeeded")


def _walk(items):
    for n in items:
        n = n.get("navigatorItem", n)
        yield n
        yield from _walk(n.get("children") or [])


def make_document(ac: Tapir, guids: list[str], azimuth: float, ref: str, name: str) -> dict:
    """A 3D Document of exactly these elements, isometric from `azimuth` (world degrees).
    Returns {"databaseId", "navigatorItemId", "matrix"}."""
    if _blocked(ac):
        raise TapirError("a dialog is open in Archicad: close it first")
    ac.call("ChangeWindow", {"windowType": "FloorPlan", "storyIndex": 0})
    had = [e for e in ac.call("GetSelectedElements", {})["elements"]]
    if had:
        ac.call("ChangeSelectionOfElements", {"removeElementsFromSelection": had})
    ac.call("ChangeSelectionOfElements", {"addElementsToSelection": [{"elementId": {"guid": g}} for g in guids]})
    if len(ac.call("GetSelectedElements", {})["elements"]) == 0:
        raise TapirError("the object could not be selected again")
    ac.call("Set3DProjectionSettings", {"axonometry": {"projectionType": "Isometric", "azimuth": azimuth % 360}})
    _post(ac, SHOW_SELECTION)
    time.sleep(3)                                              # the 3D window rebuilds with the selection only
    # the 3D window keeps its zoom when the projection turns, and a 3D Document is cropped to the window: without this
    # only the first corner showed the object, the other three were empty (test.pln, 2026-12-21)
    _post(ac, FIT_IN_WINDOW)
    time.sleep(2)
    before = {d["databaseId"]["guid"] for d in ac.call("GetDatabases", {"types": ["DocumentFrom3D"]})["databases"]}
    if surfer(ac) == "json":
        _new_document_json(ac, ref, name)
    else:
        _new_document_arm(ac, ref, name)
    new = [d for d in ac.call("GetDatabases", {"types": ["DocumentFrom3D"]})["databases"]
           if d["databaseId"]["guid"] not in before]
    if len(new) != 1 or new[0].get("referenceId") != ref:
        raise TapirError(f"expected the 3D Document {ref}, found {[(d.get('referenceId'), d.get('name')) for d in new]}")
    from .draw import _tree
    item = next(n for n in _walk(_tree(ac, "ProjectMap")) if n.get("type") == "DocumentFrom3DItem" and n.get("prefix") == ref)
    s = ac.call("Get3DDocumentSettings", {"navigatorItemId": item["navigatorItemId"]})["settings"]
    return {"databaseId": new[0]["databaseId"], "navigatorItemId": item["navigatorItemId"],
            "matrix": s["projectionSetting"]["axono"]["tranmat"]}


def _new_document_json(ac: Tapir, ref: str, name: str) -> None:
    """Dialog Surfer 0.4: RunDialogCommand arms for the dialog and posts the menu command; GetLastResult says whether
    the fields were set and OK pressed ("applied")."""
    r = _addon(ac, "DialogSurfer", "RunDialogCommand", {
        "commandId": int(NEW_3D_DOCUMENT[0].split("-")[0]), "developerId": 0, "productId": 0, "timeoutMs": 15000,
        "title": DIALOG, "press": "accept",
        "fields": [{"item": REF_ITEM, "text": ref}, {"item": NAME_ITEM, "text": name}]})
    out = (r.get("result") or {}).get("addOnCommandResponse", {})
    if not r.get("succeeded") or out.get("succeeded") is False:
        raise TapirError(f"Dialog Surfer refused New 3D Document: {r.get('error') or out.get('error')}")
    t = time.time()
    time.sleep(.5)
    while _blocked(ac) and time.time() - t < 17:
        time.sleep(.2)
    if _blocked(ac):
        raise TapirError(f"{DIALOG!r} is still open: Dialog Surfer did not confirm it; press Cancel in Archicad")
    state = None
    while time.time() - t < 17:
        res = _addon(ac, "DialogSurfer", "GetLastResult")
        state = (res.get("result") or {}).get("addOnCommandResponse", {}).get("state")
        if state != "armed":
            break
        time.sleep(.25)
    if state != "applied":
        auto = _addon(ac, "TapirCommand", "GetDialogAutoClose")
        if ((auto.get("result") or {}).get("addOnCommandResponse") or {}).get("enabled"):
            raise TapirError("Tapir's dialog auto close is on and closed New 3D Document before Dialog Surfer could fill "
                             "it: switch it off (SetDialogAutoClose)")
        raise TapirError(f"Dialog Surfer did not make the 3D Document (state {state!r})")


def _new_document_arm(ac: Tapir, ref: str, name: str) -> None:
    """The first Dialog Surfer build: an arm file it reads when the dialog opens."""
    arm = os.path.join(os.environ.get("TEMP", "."), "DialogSurfer.arm")
    with open(arm, "w", encoding="utf-8") as f:              # one shot: Dialog Surfer deletes it when it acts
        f.write(f"title={DIALOG}\nset {REF_ITEM}={ref}\nset {NAME_ITEM}={name}\npress=accept\n")
    try:
        _post(ac, NEW_3D_DOCUMENT)
        t = time.time()
        time.sleep(.5)
        while _blocked(ac) and time.time() - t < 15:
            time.sleep(.2)
        if _blocked(ac):
            raise TapirError(f"{DIALOG!r} is still open: Dialog Surfer did not confirm it; press Cancel in Archicad")
    finally:
        if os.path.exists(arm):                                # never leave an arm for a dialog the user opens later
            os.remove(arm)


# -- geometry -----------------------------------------------------------------------------------------------------------
def matrix(azimuth: float) -> list[float]:
    """Archicad's isometric for an azimuth (world degrees), as Get3DDocumentSettings returns it: at 270 the rows are
    (.866, .866, 0, 0), (-.5, .5, 1, 0), (.385, -.385, .385, 0) (test.pln, AC30, 2026-12-21). It looks from azimuth + 45."""
    f = math.radians(azimuth + 45)
    c, s = math.cos(f), math.sin(f)
    a, b = math.sqrt(1.5), math.sqrt(.5)
    return [-a * s, a * c, 0, 0, -b * c, -b * s, 1, 0, .5443 * c, .5443 * s, .3849, 0]


class Projection:
    """Object point (its own frame, mm) -> the 3D Document's 2D window (m)."""

    def __init__(self, model, matrix):
        self.model, self.m = model, matrix
        c, s = math.cos(model.angle), math.sin(model.angle)
        w = matrix[8:11]                                       # toward the camera, in world axes
        self.eye = (w[0] * c + w[1] * s, -w[0] * s + w[1] * c, w[2])   # ... in the object's frame

    def __call__(self, p):
        x, y = self.model.world((p[0], p[1]))
        q = (x / 1000, y / 1000, p[2] / 1000)
        m = self.m
        return (m[0] * q[0] + m[1] * q[1] + m[2] * q[2] + m[3], m[4] * q[0] + m[5] * q[1] + m[6] * q[2] + m[7])


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _normal(lp):
    n = [0.0, 0.0, 0.0]
    for i, a in enumerate(lp):
        b = lp[(i + 1) % len(lp)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    L = math.sqrt(_dot(n, n)) or 1.0
    return (n[0] / L, n[1] / L, n[2] / L), L / 2


def _inside(face, p, n):
    """Even-odd over all loops (holes too), in the plane's main axes."""
    k = max(range(3), key=lambda i: abs(n[i]))
    i, j = [a for a in range(3) if a != k]
    hit = False
    for lp in face:
        for a, b in zip(lp, lp[1:] + lp[:1]):
            if (a[j] > p[j]) != (b[j] > p[j]) and p[i] < a[i] + (p[j] - a[j]) * (b[i] - a[i]) / (b[j] - a[j]):
                hit = not hit
    return hit


def _hidden(model, p, eye, own):
    """Whether something else lies between p and the camera."""
    for k, part in enumerate(model.parts):
        if k == own:
            continue
        lo, hi = [b[0] for b in part["box"]], [b[1] for b in part["box"]]
        t0, t1 = 0.0, 1e9                                     # the ray against the part's box first
        for a in range(3):
            if abs(eye[a]) < 1e-9:
                if not lo[a] <= p[a] <= hi[a]:
                    t0 = 1
                    t1 = 0
            else:
                u, v = (lo[a] - p[a]) / eye[a], (hi[a] - p[a]) / eye[a]
                t0, t1 = max(t0, min(u, v)), min(t1, max(u, v))
        if t0 > t1:
            continue
        for face in part["faces"]:
            n, area = _normal(face[0])
            d = _dot(n, eye)
            if area < 1 or abs(d) < 1e-9:
                continue
            t = _dot(n, _sub(face[0][0], p)) / d
            if t > .5 and _inside(face, (p[0] + eye[0] * t, p[1] + eye[1] * t, p[2] + eye[2] * t), n):
                return True
    return False


def label_point(model, k, eye):
    """A point the camera sees on part k: the centre of its biggest face turned to the camera and not hidden."""
    best = None
    for face in model.parts[k]["faces"]:
        n, area = _normal(face[0])
        seen = _dot(n, eye) * area
        if seen <= 0:
            continue
        lp = face[0]
        c = tuple(sum(q[i] for q in lp) / len(lp) for i in range(3))
        if not _inside(face, c, n):
            continue
        p = (c[0] + n[0], c[1] + n[1], c[2] + n[2])
        if (best is None or seen > best[0]) and not _hidden(model, p, eye, k):
            best = (seen, c)
    return best and best[1]


# -- annotation ---------------------------------------------------------------------------------------------------------
def layout(model, pr: Projection, labels, scale: float, text_mm: float) -> dict:
    """Where the overall dimensions and the labels go, in the 3D Document's window (m). The preview draws this and
    Draw places it, so both are the same.
    dims: [(a, b, reference point, direction, size mm)]; labels: [(part, text, dot, mid, end)]; hidden: [text]; window."""
    lo = [min(p["box"][i][0] for p in model.parts) for i in range(3)]
    hi = [max(p["box"][i][1] for p in model.parts) for i in range(3)]
    e = pr.eye
    xn, yn = (hi[0] if e[0] > 0 else lo[0]), (hi[1] if e[1] > 0 else lo[1])     # the bottom corner nearest the camera
    pts = [pr((x, y, z)) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    cx, cy = sum(p[0] for p in pts) / 8, sum(p[1] for p in pts) / 8
    off = 10 * scale / 1000                                    # 10 mm on paper from the object
    edges = [((lo[0], yn, lo[2]), (hi[0], yn, lo[2]), hi[0] - lo[0]),
             ((xn, lo[1], lo[2]), (xn, hi[1], lo[2]), hi[1] - lo[1])]
    corners = [(xn, yn), (lo[0] if xn == hi[0] else hi[0], yn), (xn, lo[1] if yn == hi[1] else hi[1])]
    x, y = min(corners, key=lambda c: pr((c[0], c[1], lo[2]))[0])                     # height at the leftmost corner
    edges.append(((x, y, lo[2]), (x, y, hi[2]), hi[2] - lo[2]))
    dims = []
    for a, b, size in edges:
        p, q = pr(a), pr(b)
        L = math.hypot(q[0] - p[0], q[1] - p[1])
        d = ((q[0] - p[0]) / L, (q[1] - p[1]) / L)
        nrm = (-d[1], d[0])
        if ((p[0] + q[0]) / 2 - cx) * nrm[0] + ((p[1] + q[1]) / 2 - cy) * nrm[1] < 0:   # away from the object
            nrm = (-nrm[0], -nrm[1])
        dims.append((p, q, (p[0] + nrm[0] * off, p[1] + nrm[1] * off), d, size))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    win = [min(xs) - 2 * off, min(ys) - 2 * off, max(xs) + 2 * off, max(ys) + 2 * off]
    h = text_mm * scale / 1000
    x_text, rows, hidden = max(xs) + 2 * off, [], []
    for k, text in labels:
        p = label_point(model, k, pr.eye)
        if p is None:
            hidden.append(text)
        else:
            rows.append((pr(p), k, text))
    rows.sort(key=lambda r: -r[0][1])
    out, y = [], None
    for dot, k, text in rows:
        n = text.count("\n") + 1
        y = dot[1] if y is None else min(dot[1], y - (n + 1.2) * h)
        out.append((k, text, dot, (x_text - 6 * scale / 1000, dot[1]), (x_text, y)))
        y -= (n - 1) * h * 1.2
        win[2] = max(win[2], x_text + max(len(r) for r in text.split("\n")) * h * .62)
        win[1] = min(win[1], y - h)
    return {"dims": dims, "labels": out, "hidden": hidden, "window": win}


def annotate(ac: Tapir, model, pr: Projection, st: dict, labels, scale: float, record: dict, report: dict, name: str):
    """Overall width, depth and height, and the Front view's labels, in the open 3D Document. Returns its window (m)."""
    lay = layout(model, pr, labels, scale, st.get("textHeight", 2.8))
    dims = [{**st, "referencePoint": {"x": r[0], "y": r[1]}, "direction": {"x": d[0], "y": d[1]},
             "witnessPoints": [{"coordinate": {"x": p[0], "y": p[1]}}, {"coordinate": {"x": q[0], "y": q[1]}}]}
            for p, q, r, d, _ in lay["dims"]]
    want = [x[4] for x in lay["dims"]]
    out = ac.call("CreateAssociativeDimensions", {"dimensionsData": dims})["elements"]
    ok = [(i, r) for i, r in enumerate(out) if "elementId" in r]
    for i, r in enumerate(out):
        if "elementId" in r:
            record["elements"].append(r["elementId"]["guid"])
        else:
            report["failed"].append(f"{name}, dimension {i}: {str(r.get('error'))[:160]}")
    report["dimensions"] += len(ok)
    if ok:                                                     # read back and compared with the model
        data = ac.call("GetDimensionData", {"elements": [r for _, r in ok]})["dimensionsData"]
        for (i, _), dd in zip(ok, data):
            got = [w["dimensionValue"] * 1000 for w in dd.get("witnessPoints", [])][1:]
            if len(got) != 1 or abs(got[0] - want[i]) > .5:
                report["wrong"].append({"view": name, "shown": [round(g, 1) for g in got], "model": [round(want[i], 1)]})
    for t in lay["hidden"]:
        report.setdefault("notes", []).append(f"{name}: {t!r} is hidden from this corner, no label")
    pen = st.get("textPen", 1)
    data = [{"labelClass": "Text", "textWay": "Horizontal", "text": text, "parentElementId": {"guid": model.parts[k]["guid"]},
             "style": {"fontName": st.get("textStyle", {}).get("fontName", "Arial Narrow"),
                       "height": st.get("textHeight", 2.8), "penIndex": pen, "anchor": "LeftMiddle"},
             "leaderLine": {"hasLeaderLine": True, "framed": False, "penIndex": pen, "leaderShape": "Segmented",
                            "anchorPoint": "Middle", "arrowType": "FullCircle", "arrowVisible": True,
                            "arrowPenIndex": pen, "arrowSize": 1.0},
             "begCoordinate": {"x": dot[0], "y": dot[1]}, "midCoordinate": {"x": mid[0], "y": mid[1]},
             "endCoordinate": {"x": end[0], "y": end[1]}} for k, text, dot, mid, end in lay["labels"]]
    if data:
        out = ac.call("CreateLabels", {"labelsData": data})["elements"]
        again = [i for i, o in enumerate(out) if "elementId" not in o]
        if again:                                              # a part Archicad will not tie a label to here
            for i, o in zip(again, ac.call("CreateLabels", {"labelsData": [
                    {kk: v for kk, v in data[i].items() if kk != "parentElementId"} for i in again]})["elements"]):
                out[i] = o
        for d, o in zip(data, out):
            if "elementId" in o:
                record["elements"].append(o["elementId"]["guid"])
                report["labels"] = report.get("labels", 0) + 1
            else:
                report["failed"].append(f"{name}, label {d['text']!r}: {str(o.get('error'))[:140]}")
    return lay["window"]
