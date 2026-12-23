"""The arrangement of drawings on layout pages, as plain data (no tkinter, no Archicad), so the window and the tests share it.

An arrangement is a dict: {"pages": [[{name, x, y}]], "tray": [name], "sizes": {name: [w, h]}, "key": master key,
"area": [x0, y0, x1, y1], "per_page": "Auto"|n, "separate": bool}. x, y = lower left corner of the drawing's window on the
paper, mm, from the lower left corner of the sheet. `items` = {name: {name, kind, scale, w, h, floor, ...}} in paper mm.
Every operation returns a new arrangement; nothing is moved or packed unless asked (empty space stays empty).
"""
from __future__ import annotations

import copy
import re

from . import sheets

EPS = 1e-6
SNAP = 3.0                                                    # mm
KINDS = {"plan": "Plans", "elevation": "Elevations", "section": "Sections", "detail": "Details", "iso": "Isometrics", "schedule": "Schedules"}
RULES = ("name_rule", "id_rule", "first")


def auto(items, area, key="", per_page=None, separate=True, others=()):
    """The automatic arrangement (sheets.pack). Returns (arrangement, [(name, why)] of views too large for the area)."""
    vs = list(items.values()) if isinstance(items, dict) else list(items)
    pages, left = sheets.pack(vs, area, sheets.GAP, others, per_page, separate)
    placed = {p["name"] for pg in pages for p in pg}
    return {"pages": pages, "tray": [v["name"] for v in vs if v["name"] not in placed], "sizes": {v["name"]: [round(v["w"], 2), round(v["h"], 2)] for v in vs},
            "key": key, "area": [round(c, 2) for c in area], "per_page": per_page or "Auto", "separate": separate}, left


def rect(items, p):
    v = items[p["name"]]
    return p["x"], p["y"], p["x"] + v["w"], p["y"] + v["h"]


def problems(arr, items, area):
    """[(page index, kind, names, words)] with kind "overlap" or "outside". Touching edges are fine."""
    out = []
    for i, pg in enumerate(arr["pages"]):
        for p in pg:
            r = rect(items, p)
            if r[0] < area[0] - .05 or r[1] < area[1] - .05 or r[2] > area[2] + .05 or r[3] > area[3] + .05:
                out.append((i, "outside", (p["name"],), f"Page {i + 1}: {p['name']} is outside the free area."))
        for k, p in enumerate(pg):
            for q in pg[k + 1:]:
                a, b = rect(items, p), rect(items, q)
                if a[0] < b[2] - EPS and b[0] < a[2] - EPS and a[1] < b[3] - EPS and b[1] < a[3] - EPS:
                    out.append((i, "overlap", (p["name"], q["name"]), f"Page {i + 1}: {p['name']} overlaps {q['name']}."))
    return out


def bad_names(probs, page):
    return {n for i, _, names, _ in probs if i == page for n in names}


def _copy(arr):
    return copy.deepcopy(arr)


def _take(arr, name):
    for pg in arr["pages"]:
        pg[:] = [p for p in pg if p["name"] != name]
    arr["tray"] = [n for n in arr["tray"] if n != name]


def _axis(area_lo, area_hi, size, t, all_, mates, gap):
    """Where a drawing of `size` may snap along one axis: [(position, guide position, word)]. all_ and mates: (low, high) of the
    other drawings on the page, and of those beside it (they share its row, or its column for the vertical axis)."""
    out = [(area_lo, area_lo, "edge"), (area_hi - size, area_hi, "edge"), ((area_lo + area_hi - size) / 2, (area_lo + area_hi) / 2, "centre")]
    for a, b in all_:
        out += [(a, a, "aligned"), (b - size, b, "aligned"), ((a + b - size) / 2, (a + b) / 2, "aligned")]
    for a, b in mates:
        out += [(b + gap, b + gap, f"{gap:g} mm"), (a - gap - size, a - gap, f"{gap:g} mm")]
    mid = t + size / 2
    lo = max((b for a, b in mates if (a + b) / 2 < mid), default=area_lo)
    hi = min((a for a, b in mates if (a + b) / 2 >= mid), default=area_hi)
    if mates and hi - lo > size:                              # the same space on both sides
        out.append(((lo + hi - size) / 2, (lo + hi) / 2, "equal space"))
    for a, b in mates:                                        # the distance a neighbour keeps from the edge, repeated
        for m in (a - area_lo, area_hi - b):
            if m > gap / 2:
                out += [(b + m, b + m, "same distance"), (a - m - size, a - m, "same distance"), (area_lo + m, area_lo + m, "same distance"),
                        (area_hi - m - size, area_hi - m, "same distance")]
    return out


def snap_guides(arr, items, area, page, name, x, y, tol=SNAP, gap=sheets.GAP):
    """(x, y, guides): x, y pulled, each on its own, to the nearest of: the free area's edges and centre, other drawings' edges,
    centres and floor line, 6 mm beside them, equal space between neighbours, the distance a neighbour keeps from the edge, and
    the same distance from the top or bottom as from the side. guides = [("x"|"y", position, word)] for the window to show."""
    v = items[name]
    rs = [(p, items[p["name"]], rect(items, p)) for p in arr["pages"][page] if p["name"] != name]
    near = lambda t, c: min((q for q in c if abs(q[0] - t) <= tol), key=lambda q: abs(q[0] - t), default=None)   # noqa: E731
    beside = [(r[0], r[2]) for *_, r in rs if r[1] < y + v["h"] and r[3] > y]
    gx = near(x, _axis(area[0], area[2], v["w"], x, [(r[0], r[2]) for *_, r in rs], beside, gap))
    x = gx[0] if gx else x
    above = [(r[1], r[3]) for *_, r in rs if r[0] < x + v["w"] and r[2] > x]
    ys = _axis(area[1], area[3], v["h"], y, [(r[1], r[3]) for *_, r in rs], above, gap)
    if v.get("floor") is not None:
        ys = [(p["y"] + o["floor"] - v["floor"], p["y"] + o["floor"], "floor line") for p, o, _ in rs if o.get("floor") is not None] + ys
    for m in (x - area[0], area[2] - x - v["w"]):             # as far from the top or bottom as from the side
        if m > gap / 2:
            ys += [(area[3] - m - v["h"], area[3] - m, "same distance"), (area[1] + m, area[1] + m, "same distance")]
    gy = near(y, ys)
    return x, gy[0] if gy else y, [(a, g[1], g[2]) for a, g in (("x", gx), ("y", gy)) if g]


def snap(arr, items, area, page, name, x, y, tol=SNAP, gap=sheets.GAP):
    return snap_guides(arr, items, area, page, name, x, y, tol, gap)[:2]


def centre(arr, items, area, page):
    """The page's drawings as one group to the middle of the free area; what they are to each other stays."""
    a = _copy(arr)
    rs = [rect(items, p) for p in a["pages"][page]]
    if rs:
        dx = (area[0] + area[2] - min(r[0] for r in rs) - max(r[2] for r in rs)) / 2
        dy = (area[1] + area[3] - min(r[1] for r in rs) - max(r[3] for r in rs)) / 2
        for p in a["pages"][page]:
            p["x"], p["y"] = round(p["x"] + dx, 2), round(p["y"] + dy, 2)
    return a


def space_evenly(arr, items, area, page):
    """Equal space from the edges and between the drawings: across in every row, and up and down between the rows. Drawings of a
    row keep their height to each other (floor line). ValueError when they do not fit like that."""
    a = _copy(arr)
    rows = []
    for p in sorted(a["pages"][page], key=lambda p: -rect(items, p)[3]):
        r = rect(items, p)
        for row in rows:                                      # a row: drawings that share at least half their height
            if any(min(r[3], q[3]) - max(r[1], q[1]) > .5 * min(r[3] - r[1], q[3] - q[1]) for q in (rect(items, o) for o in row)):
                row.append(p)
                break
        else:
            rows.append([p])
    box = [(min(rect(items, p)[1] for p in row), max(rect(items, p)[3] for p in row)) for row in rows]
    up = (area[3] - area[1] - sum(t - b for b, t in box)) / (len(rows) + 1)
    if any(sum(items[p["name"]]["w"] for p in row) > area[2] - area[0] for row in rows) or up < 0:
        raise ValueError("These drawings do not fit beside each other with equal space. Move one to another page first")
    top = area[3]
    for row, (b, t) in zip(rows, box):
        top -= up
        g = (area[2] - area[0] - sum(items[p["name"]]["w"] for p in row)) / (len(row) + 1)
        x = area[0] + g
        for p in sorted(row, key=lambda p: p["x"]):
            p["x"], p["y"] = round(x, 2), round(p["y"] + top - t, 2)
            x += items[p["name"]]["w"] + g
        top -= t - b
    return a


def move(arr, name, page, x, y):
    """Put `name` on `page` at x, y (taking it from wherever it was, a page or the tray)."""
    a = _copy(arr)
    _take(a, name)
    a["pages"][page].append({"name": name, "x": round(x, 2), "y": round(y, 2)})
    return a


def to_tray(arr, name):
    a = _copy(arr)
    _take(a, name)
    a["tray"].append(name)
    return a


def spot(arr, items, area, page, name, gap=sheets.GAP):
    """The top-most, then left-most free place on `page` for `name` that overlaps nothing and lies in the area, or None."""
    v = items[name]
    rs = [rect(items, p) for p in arr["pages"][page] if p["name"] != name]
    xs = sorted({area[0], *(r[2] + gap for r in rs), *(r[0] for r in rs)})
    ys = sorted({area[3] - v["h"], *(r[1] - gap - v["h"] for r in rs), *(r[3] + gap for r in rs)}, reverse=True)
    for y in ys:
        for x in xs:
            if x < area[0] - EPS or y < area[1] - EPS or x + v["w"] > area[2] + EPS or y + v["h"] > area[3] + EPS:
                continue
            if all(x >= r[2] - EPS or r[0] >= x + v["w"] - EPS or y >= r[3] - EPS or r[1] >= y + v["h"] - EPS for r in rs):
                return x, y
    return None


def restore(arr, items, area, name, page=None):
    """Bring a drawing from the tray onto `page` (or the first page with room, else a new page). Returns (arrangement, page)."""
    a = _copy(arr)
    for i in ([page] if page is not None else []) + [k for k in range(len(a["pages"])) if k != page]:
        at = spot(a, items, area, i, name)
        if at:
            return move(a, name, i, *at), i
    a = add_page(a)
    return move(a, name, len(a["pages"]) - 1, *(spot(a, items, area, len(a["pages"]) - 1, name) or (area[0], area[1]))), len(a["pages"]) - 1


def put_on(arr, items, area, name, page):
    """`name` onto exactly this page: a free place when there is one, else its corner, where it shows red until it is moved."""
    a = to_tray(arr, name)
    return move(a, name, page, *(spot(a, items, area, page, name) or (area[0], area[3] - items[name]["h"])))


def add_page(arr, at=None):
    a = _copy(arr)
    at = len(a["pages"]) if at is None else at
    _own(a).insert(at, {})
    a["pages"].insert(at, [])
    return a


def remove_page(arr, i):
    """Remove page i; only an empty page can go (ValueError otherwise)."""
    if arr["pages"][i]:
        raise ValueError("Only an empty page can be deleted: move its drawings off first")
    a = _copy(arr)
    _own(a).pop(i)
    del a["pages"][i]
    return a


def drop_page(arr, i):
    """Remove page i; its drawings go to the tray, never lost."""
    a = _copy(arr)
    _own(a).pop(i)
    a["tray"] += [p["name"] for p in a["pages"].pop(i)]
    return a


def move_page(arr, i, j):
    a = _copy(arr)
    own = _own(a)
    own.insert(j, own.pop(i))
    a["pages"].insert(j, a["pages"].pop(i))
    return a


# ---- names and IDs of the layouts --------------------------------------------------------------------------------------
def _own(arr):
    """What was typed for single pages: one {name, id} per page, in step with the pages. An older arrangement has none."""
    own = arr.setdefault("own", [])
    own += [{} for _ in range(len(arr["pages"]) - len(own))]
    return own


def titles(arr, items, name="Layout #", plain=False):
    """[(name, ID)] per page; an empty ID means Archicad numbers the layout. The rules hold for every page: # is the page number
    (## with a zero in front), <type> what is on the page. A name or ID typed for one page wins, unless `plain`."""
    out, own = [], arr.get("own", [])
    for i, page in enumerate(arr["pages"]):
        kinds = {items[p["name"]]["kind"] for p in page if p["name"] in items}
        word = KINDS.get(next(iter(kinds)), "Drawings") if len(kinds) == 1 else "Drawings"
        fill = lambda t: re.sub("#+", lambda m: str(i + arr.get("first", 1)).zfill(len(m[0])), t).replace("<type>", word).strip()   # noqa: E731, B023
        mine = own[i] if i < len(own) and not plain else {}
        out.append((mine.get("name") or fill(arr.get("name_rule") or name), mine.get("id") or fill(arr.get("id_rule") or "")))
    return out


def set_title(arr, i, what, text):
    """Type a name or ID ("name" | "id") for page i; an empty text gives the page back to the rule."""
    a = _copy(arr)
    own = _own(a)[i]
    own.pop(what, None)
    if text.strip():
        own[what] = text.strip()
    return a


def same_id(names):
    """The first ID two pages share, or ""."""
    ids = [d for _, d in names if d]
    return next((d for d in ids if ids.count(d) > 1), "")


def reconcile(saved, items, area, key):
    """The saved arrangement against the views as they are now. Returns (arrangement, notes). New views go to the tray, views
    that are gone disappear; a changed size is noted (and shows red if it no longer fits); a changed master or free area is
    noted and sets arr["stale"], so the window can offer "Arrange again" instead of moving anything silently."""
    a, notes = _copy(saved), []
    a["tray"] = [n for n in a["tray"] if n in items]
    for pg in a["pages"]:
        pg[:] = [p for p in pg if p["name"] in items]
    seen = {p["name"] for pg in a["pages"] for p in pg} | set(a["tray"])
    for n in items:
        if n not in seen:
            a["tray"].append(n)
            notes.append(f"New view {n} is in the Not placed tray.")
    for n, (w, h) in a.get("sizes", {}).items():
        v = items.get(n)
        if v and (abs(v["w"] - w) > .5 or abs(v["h"] - h) > .5):
            notes.append(f"{n} changed size ({w:.0f} x {h:.0f} -> {v['w']:.0f} x {v['h']:.0f} mm).")
    a["sizes"] = {n: [round(v["w"], 2), round(v["h"], 2)] for n, v in items.items()}
    if a.get("key") != key or any(abs(x - y) > .1 for x, y in zip(a.get("area", area), area)):
        a["stale"] = True
        notes.append("The master or the free area changed since this arrangement was made. Arrange again fits it to the new area.")
    else:
        a.pop("stale", None)
    a["key"], a["area"] = key, [round(c, 2) for c in area]
    return a, notes


def reasons(probs, arr=None):
    """One plain sentence for the Create button, or "" when nothing blocks it."""
    if not probs:
        return ""
    return probs[0][3] + (f" (and {len(probs) - 1} more problem{'s' * (len(probs) > 2)})" if len(probs) > 1 else "")


def finished(arr):
    """The pages as make_layouts takes them: [[{name, x, y}]], empty pages included."""
    return [[dict(p) for p in pg] for pg in arr["pages"]]
