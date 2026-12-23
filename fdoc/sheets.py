"""Layouts: the project's master layouts, the free area on each, the packing of views into it, and the layouts and
Drawings in Archicad. The first half is pure (numbers in, numbers out, no Archicad); the second half talks to Archicad.

Paper coordinates are mm from the lower left corner of the sheet; Archicad's layout coordinates are metres, same origin.
A view is described by its window (metres, in the view's own coordinates) and its scale, as the manifest keeps them, so
layouts can be made later without drawing again.
"""
from __future__ import annotations

import json
import time

from .tapir import Tapir, TapirError

GAP = 6.0                                                     # mm between views
BLANK, BLANK_SIZE, BLANK_MARGIN = "FDOC A4 blank", (297.0, 210.0), 6.0
RANK = {"plan": 0, "elevation": 1, "section": 2, "detail": 3, "iso": 4}
SCALES = (2, 5, 10, 20, 25, 50, 100, 200)
OLDER = "Draw the views once more first: this record has no scale and window to place them with"


# ---- pure: free area and packing ------------------------------------------------------------------------------
def free_area(frame, boxes):
    """The largest empty rectangle inside `frame` that no box cuts through. Boxes are (x0, y0, x1, y1); a line or a point
    (zero width) blocks too. Rectangles touching a box edge are fine."""
    fx0, fy0, fx1, fy1 = frame
    hit = [(max(a, fx0), max(b, fy0), min(c, fx1), min(d, fy1)) for a, b, c, d in boxes if a <= fx1 and c >= fx0 and b <= fy1 and d >= fy0]
    xs = sorted({fx0, fx1, *(x for b in hit for x in (b[0], b[2]))})
    best, area = None, 0.0
    for i, x0 in enumerate(xs):
        for x1 in xs[i + 1:]:
            ys, top = sorted((b[1], b[3]) for b in hit if b[0] < x1 and b[2] > x0), fy0
            for lo, hi in ys + [(fy1, fy1)]:
                if lo - top > 0 and (x1 - x0) * (lo - top) > area:
                    best, area = (x0, top, x1, lo), (x1 - x0) * (lo - top)
                top = max(top, hi)
    return best or frame


def default_area(m):
    """Where views may go on master `m` (a dict from `masters`): the free part of its frame, else the paper minus margins."""
    w, h = m["size"]
    if m.get("frame"):
        got = free_area(m["frame"], [b[:4] for b in m["boxes"] if b[4] != "Hotspot" and list(b[:4]) != list(m["frame"])])
        if (got[2] - got[0]) * (got[3] - got[1]) > .1 * w * h:
            return [round(c, 1) for c in got]
    l, b, r, t = (max(c, BLANK_MARGIN) if m["name"] == BLANK else c for c in m.get("margins", (0, 0, 0, 0)))
    return [l, b, w - r, h - t]


def _row_height(row):
    on = [v for v in row if v.get("floor") is not None]       # elevations and sections stand on one floor line
    below = max((v["floor"] for v in on), default=0.0)
    above = max((v["h"] - v["floor"] for v in on), default=0.0)
    return max(below + above, max((v["h"] for v in row if v.get("floor") is None), default=0.0)), below


def _advice(v, area, others):
    aw, ah = area[2] - area[0], area[3] - area[1]
    s = [f"1:{n}" for n in SCALES if n > v["scale"] and v["w"] * v["scale"] / n <= aw and v["h"] * v["scale"] / n <= ah][:1]
    big = [o for o in others if o["w"] >= v["w"] and o["h"] >= v["h"]]
    m = min(big, key=lambda o: o["w"] * o["h"])["name"] if big else ""
    tips = ([f"scale {s[0]}"] if s else []) + ([f"master {m}"] if m else [])
    return f"{v['w']:.0f} x {v['h']:.0f} mm at 1:{v['scale']} does not fit the free area {aw:.0f} x {ah:.0f} mm" + (
        f"; it would fit at {' or on '.join(tips)}" if tips else "; no listed scale or master fits")


def misfits(views, area, name, others=()):
    """(names of the views too large for `area`, one plain sentence with what would help, or "")."""
    aw, ah = area[2] - area[0], area[3] - area[1]
    big = [v for v in views if v["w"] > aw + 1e-6 or v["h"] > ah + 1e-6]
    if not big:
        return [], ""
    now = max(v["scale"] for v in big)
    s = next((n for n in SCALES if n > now and all(v["w"] * v["scale"] / n <= aw and v["h"] * v["scale"] / n <= ah for v in big)), None)
    ok = [o for o in others if all(v["w"] <= o["w"] and v["h"] <= o["h"] for v in big)]
    tips = ([f"scale 1:{s}"] if s else []) + ([f"master {min(ok, key=lambda o: o['w'] * o['h'])['name']}"] if ok else [])
    n = len(big)
    return [v["name"] for v in big], (f"{n} drawing{'s are' if n > 1 else ' is'} too big for {name}: {', '.join(v['name'] for v in big)}. The free area is "
                                      f"{aw:.0f} x {ah:.0f} mm, the largest needs {max(v['w'] for v in big):.0f} x {max(v['h'] for v in big):.0f} mm. "
                                      + (f"Try {' or '.join(tips)}." if tips else "No listed scale or master fits."))


def pack(views, area, gap=GAP, others=(), per_page=None, separate=False):
    """Shelf packing from the top left of `area` = (x0, y0, x1, y1).
    views: [{name, kind, scale, w, h, floor}] in paper mm; `floor` = mm from the window's bottom to the object's floor line
    (elevations, sections) or None. `others`: [{name, w, h}] free areas of other masters, for the advice.
    Order: plans, elevations, sections, details, isometrics. With `separate`, every kind starts on a new page. `per_page`
    = most views on one page (None: as many as fit). Views of a row share a bottom line, elevations and sections stand on
    one floor line. A view that does not fit alone is not placed. Scales are never changed.
    Returns (pages, left_out): pages = [[{name, x, y}]] with x, y the lower left of the window; left_out = [(name, why)]."""
    ordered = sorted(views, key=lambda v: RANK.get(v["kind"], 9))
    groups = [[v for v in ordered if v["kind"] == k] for k in dict.fromkeys(v["kind"] for v in ordered)] if separate else [ordered]
    out, left = [], []
    for g in groups:
        p, l = _pack(g, area, gap, others, per_page)
        out += p
        left += l
    return out, left


def _pack(ordered, area, gap, others, per_page):
    ax0, ay0, ax1, ay1 = area
    aw, ah = ax1 - ax0, ay1 - ay0
    pages, left = [[[]]], []
    for v in ordered:
        if v["w"] > aw + 1e-6 or v["h"] > ah + 1e-6:
            left.append((v["name"], _advice(v, area, others)))
            continue
        while True:
            page = pages[-1]
            row = page[-1]
            used = sum(_row_height(r)[0] for r in page[:-1]) + gap * (len(page) - 1) + _row_height(row + [v])[0]
            across = sum(x["w"] for x in row) + gap * len(row) + v["w"]
            if per_page and sum(len(r) for r in page) >= per_page:
                pages.append([[]])
            elif across <= aw + 1e-6 and used <= ah + 1e-6:
                row.append(v)
                break
            elif row:
                page.append([])
            elif len(page) > 1:
                page.pop()
                pages.append([[]])
    out = []
    for page in pages:
        top, got = ay1, []
        for row in page:
            if not row:
                continue
            h, below = _row_height(row)
            x = ax0
            for v in row:
                got.append({"name": v["name"], "x": x, "y": top - h + (below - v["floor"] if v.get("floor") is not None else 0.0)})
                x += v["w"] + gap
            top -= h + gap
        if got:
            out.append(got)
    return out, left


def views_of(manifest):
    """[{name, kind, scale, w, h, floor, saved, window}] from the manifest, in drawing order. Raises for an older record."""
    out = []
    for k, r in manifest.get("views", {}).items():
        if not r.get("saved_view"):
            continue
        if not (r.get("scale") and r.get("window")):
            raise TapirError(OLDER)
        x0, y0, x1, y1 = r["window"]
        s = r["scale"]
        out.append({"name": r.get("name", k), "kind": r.get("kind", "plan"), "scale": s, "w": (x1 - x0) * 1000 / s, "h": (y1 - y0) * 1000 / s,
                    "floor": (r["floor_v"] - y0) * 1000 / s if r.get("floor_v") is not None else None,
                    "saved": {"guid": r["saved_view"]}, "window": r["window"]})
    return out


# ---- Archicad: masters ----------------------------------------------------------------------------------------
def tree(ac: Tapir, kind: str) -> list[dict]:
    out = []

    def walk(n):
        n = n.get("navigatorItem", n)
        out.append(n)
        for c in n.get("children") or []:
            walk(c)
    walk(ac.api("GetNavigatorItemTree", {"navigatorTreeId": {"type": kind}})["navigatorTree"]["rootItem"])
    return out


def masters(ac: Tapir) -> list[dict]:
    """The project's master layouts: [{name, nav, db, size, margins, frame, boxes}], sizes and boxes in mm. `boxes` are what is
    drawn on the master: (x0, y0, x1, y1, type). `frame` is the largest PolyLine. FDOC's own blank master is always offered."""
    dbs = ac.call("GetDatabases", {"types": ["MasterLayout"]})["databases"]
    nav = {n["name"]: n["navigatorItemId"] for n in tree(ac, "LayoutBook") if n.get("type") == "MasterLayoutItem"}
    sets = ac.call("GetLayoutSettings", {"layoutDatabaseIds": [{"databaseId": d["databaseId"]} for d in dbs]})["layoutSettings"] if dbs else []
    out = []
    for d, s in zip(dbs, sets):
        ids = ac.call("GetAllElements", {"databases": [{"databaseId": d["databaseId"]}]}).get("elements", [])
        boxes = []
        for i in range(0, len(ids), 100):
            some = [{"elementId": e["elementId"]} for e in ids[i:i + 100]]
            for b, x in zip(ac.call("Get2DBoundingBoxes", {"elements": some})["boundingBoxes2D"], ac.call("GetDetailsOfElements", {"elements": some})["detailsOfElements"]):
                b = b.get("boundingBox2D")
                if b:
                    boxes.append([round(b[k] * 1000, 2) for k in ("xMin", "yMin", "xMax", "yMax")] + [x.get("type", "")])
        out.append(_master(d["name"], nav.get(d["name"]), d["databaseId"], s, boxes))
    if BLANK not in {m["name"] for m in out}:
        out.append(blank())
    return out


def blank() -> dict:
    return _master(BLANK, None, None, {"horizontalSize": BLANK_SIZE[0], "verticalSize": BLANK_SIZE[1]}, [])


def _master(name, nav, db, s, boxes):
    lines = [b for b in boxes if b[4] == "PolyLine"]
    return {"name": name, "nav": nav, "db": db, "size": [s["horizontalSize"], s["verticalSize"]],
            "margins": [s.get(k, 0) for k in ("leftMargin", "bottomMargin", "rightMargin", "topMargin")],
            "frame": max(lines, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))[:4] if lines else None, "boxes": boxes}


def key(m):
    """What the adjusted free area is remembered under."""
    return f"{m['name']}|{m['size'][0]:g}x{m['size'][1]:g}"


# ---- Archicad: layouts ----------------------------------------------------------------------------------------
def _delete(ac, guids, report, what):
    """Delete elements of the manifest that are still there; the ones Archicad refuses are reported and returned."""
    stuck = []
    have = [g for g, d in zip(guids, ac.call("GetDetailsOfElements", {"elements": [{"elementId": {"guid": g}} for g in guids]})["detailsOfElements"]) if "error" not in d] if guids else []
    if have:
        ids = [{"elementId": {"guid": g}} for g in have]
        ac.call("UnlockElements", {"elements": ids})
        res = ac.call("DeleteElements", {"elements": ids}).get("executionResults", [])
        for g, r in zip(have, res):
            if not r.get("success"):
                stuck.append(g)
                report["failed"].append(f"{what} not removed: {g[:8]}: {r.get('error', {}).get('message', '')[:120]}")
        time.sleep(1)
    return stuck


def _remove_layouts(ac, guids, report):
    """Delete FDOC's own layouts by name, only when exactly one item carries that name (never guess which is ours).
    Returns the ones that are still there."""
    if not guids:
        return []
    names = [s.get("layoutName", "") for s in ac.call("GetLayoutSettings", {"layoutDatabaseIds": [{"databaseId": {"guid": g}} for g in guids]})["layoutSettings"]]
    items = [n for n in tree(ac, "LayoutBook") if n.get("type") == "LayoutItem"]
    full = lambda n: f"{n['prefix']} {n['name']}".strip()     # noqa: E731
    gone = []
    for x in names:
        hit = [n for n in items if full(n) == x]
        if len(hit) == 1:
            gone.append({"navigatorItemId": hit[0]["navigatorItemId"]})
        else:
            report["failed"].append(f"layout {x!r} not removed: {len(hit)} items carry that name")
    if gone:
        ac.call("DeleteNavigatorItems", {"navigatorItemIds": gone})
    have = {d["databaseId"]["guid"] for d in ac.call("GetDatabases", {"types": ["Layout"]})["databases"]}
    return [g for g in guids if g in have]


def make_layouts(ac: Tapir, manifest: dict, master: dict, area, label: str, report: dict, tell=lambda t, p=None: None, others=(), pages=None, save=lambda: None, titles=None) -> None:
    """Put the views of the manifest on layouts of `master`: on `pages` (the user's arrangement, [[{name, x, y}]], empty pages
    allowed) or, without, packed into `area` by kind. A rerun with the same master reuses FDOC's own
    layouts of this set; another master gets new layouts and the old ones go. Only what the manifest lists is ever deleted.
    `titles`: [(name, ID)] per page, an empty ID leaves the number to Archicad; None = `label` and the page number.
    `save` writes the manifest after every step, so an interrupted run leaves nothing that FDOC does not know as its own."""
    items = views_of(manifest)
    if not items:
        raise TapirError(OLDER if manifest.get("views") else "Nothing has been drawn for this object yet")
    have = {d["databaseId"]["guid"] for d in ac.call("GetDatabases", {"types": ["Layout"]})["databases"]}
    view_map = {n["navigatorItemId"]["guid"] for n in tree(ac, "ViewMap")}
    for v in [v for v in items if v["saved"]["guid"] not in view_map]:
        report["failed"].append(f"{v['name']}: its saved view is gone from the View Map; draw it again")
    items = [v for v in items if v["saved"]["guid"] in view_map]
    if not items:                                             # before anything of the last run is taken away
        raise TapirError("The saved views of this set are gone from the View Map: draw them again first")
    if pages is None:
        pages, left = pack(items, area, GAP, others, None, True)
        report["failed"] += [f"{n}: {why}" for n, why in left]
    else:
        have_names = {v["name"] for v in items}
        titles = titles or [(f"{label} {k + 1}", "") for k in range(len(pages))]
        got = [([p for p in pg if p["name"] in have_names], t, bool(pg)) for pg, t in zip(pages, titles)]
        got = [g for g in got if g[0] or not g[2]]             # a page whose drawings could not be made is not a blank page
        pages, titles = [g[0] for g in got], [g[1] for g in got]
        left = [n for n in have_names if not any(p["name"] == n for pg in pages for p in pg)]
    titles = titles or [(f"{label} {k + 1}", "") for k in range(len(pages))]
    old = [g for g in manifest.get("layouts", []) if g in have]
    stale = [g for g in manifest.get("old_layouts", []) if g in have]      # an earlier run could not delete these: never reused
    was = manifest.get("layout_master", {}).get("key") or f"{BLANK}|{BLANK_SIZE[0]:g}x{BLANK_SIZE[1]:g}"      # layouts of the old A4 route
    same = was == key(master)
    tell("Removing the drawings of the last layouts...", .1)
    manifest["leftover"] = manifest.get("leftover", []) + _delete(ac, manifest.get("drawings", []), report, "drawing")   # the next draw tries again
    manifest["drawings"] = []
    save()
    keep = old[:len(pages)] if same else []
    made = []
    for k in range(len(pages)):
        if k < len(keep):
            made.append({"guid": keep[k]})
            continue
        tell(f"Making layout {k + 1} of {len(pages)} on {master['name']}...", .2 + .3 * k / len(pages))
        data = {"layoutName": titles[k][0], "position": "last"}
        if master["nav"]:
            data["masterNavigatorItemId"] = master["nav"]
        else:                                                 # FDOC's own blank master, made by the first layout that names it
            W, H = master["size"]
            data.update(masterLayoutName=BLANK, paperWidth=W, paperHeight=H,
                        layoutParameters={"horizontalSize": W, "verticalSize": H, "leftMargin": 0, "topMargin": 0, "rightMargin": 0, "bottomMargin": 0})
        got = ac.call("CreateLayout", {"layoutsData": [data]})["databases"][0]
        if "databaseId" not in got:
            raise TapirError(f"layout not made: {json.dumps(got)[:300]}")
        made.append(got["databaseId"])
        manifest.setdefault("layouts", []).append(got["databaseId"]["guid"])
        save()
    new = {m["guid"] for m in made}
    spare = [g for g in old if g not in new] + stale           # sheets of another master, or more than this run needs
    manifest["layouts"], manifest["old_layouts"] = [m["guid"] for m in made], spare
    manifest["layout_master"] = {"name": master["name"], "key": key(master), "area": [round(c, 1) for c in area]}
    save()
    if made:                                                  # reused layouts too: the names may have changed
        res = ac.call("SetLayoutSettings", {"layoutsData": [{"layoutDatabaseId": m, "layoutName": n, "customLayoutNumbering": bool(i), "customLayoutNumber": i}
                                                            for m, (n, i) in zip(made, titles)]}).get("executionResults", [])
        report["failed"] += [f"name or ID of layout {n!r} refused: {r.get('error', {}).get('message', '')[:140]}"
                             for r, (n, _) in zip(res, titles) if not r.get("success")]
    drawn = 0
    for k, page in enumerate(pages):
        data = []
        for p in page:
            v = next(x for x in items if x["name"] == p["name"])
            mx0, my0, mx1, my1 = v["window"]
            s, L = v["scale"], (p["x"] / 1000, p["y"] / 1000)
            cw, ch = (mx1 - mx0) / s, (my1 - my0) / s
            data.append({"navigatorItemId": v["saved"], "layoutDatabaseId": made[k], "name": v["name"],
                         "position": {"x": L[0] - mx0 / s, "y": L[1] - my0 / s},      # where the view's model origin sits on the sheet
                         "clipPolygon": [{"x": L[0], "y": L[1]}, {"x": L[0] + cw, "y": L[1]}, {"x": L[0] + cw, "y": L[1] + ch}, {"x": L[0], "y": L[1] + ch}]})
        for r, d in zip(ac.call("CreateDrawings", {"drawingsData": data})["elements"], data):
            if "elementId" in r:
                manifest["drawings"].append(r["elementId"]["guid"])
                drawn += 1
            else:
                report["failed"].append(f"drawing {d['name']}: {str(r.get('error'))[:160]}")
        save()
    if manifest["drawings"]:                                  # the colours of the saved view, as in the View Map
        ac.call("SetDetailsOfElements", {"elementsWithDetails": [{"elementId": {"guid": g}, "details": {
            "typeSpecificDetails": {"colorMode": "OriginalColors", "titleLibraryPartIndex": 0}}} for g in manifest["drawings"]]})
    if spare:
        tell("Removing FDOC's old layouts...", .9)
        manifest["old_layouts"] = _remove_layouts(ac, spare, report)
    report["sheets"], report["placed"], report["master"], report["left"] = len(pages), drawn, master["name"], len(left)
    report["left_names"] = [x if isinstance(x, str) else x[0] for x in left]
