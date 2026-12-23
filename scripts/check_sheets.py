"""Acceptance check of the layout packing on the saved boxes of the four masters (config/masters_sample.json).
No Archicad. Fails when the free area is not the one beside or above the title block, or when packed views overlap, leave
the area, change the order plans > elevations > sections > details > isometrics, or are shrunk or dropped without advice."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fdoc import pages as pgs, sheets                                                # noqa: E402

masters = json.loads((Path(__file__).resolve().parents[1] / "config" / "masters_sample.json").read_text("utf-8")) + [sheets.blank()]
expect = {"A3 Landscape": (341, None), "A2 Landscape": (515, None), "A1 Landscape": (762, None)}     # right edge of the free area
fails = []
views = []                                                             # mm on paper; mixed kinds, scales and floor lines
for i, (kind, w, h, fl, s) in enumerate([("iso", 90, 80, None, 10), ("section", 60, 120, 15, 10), ("plan", 70, 55, None, 10), ("elevation", 80, 95, 12, 10),
                                         ("detail", 50, 50, None, 2), ("elevation", 70, 100, 5, 10), ("plan", 70, 55, None, 10), ("section", 55, 90, 9, 10),
                                         ("elevation", 400, 300, 4, 5)]):
    views.append({"name": f"{kind} {i}", "kind": kind, "scale": s, "w": w, "h": h, "floor": fl})
rank = sheets.RANK
for m in masters:
    a = sheets.default_area(m)
    if m["name"] in expect and abs(a[2] - expect[m["name"]][0]) > .5:
        fails.append(f"{m['name']}: free area right edge {a[2]}, expected {expect[m['name']][0]}")
    if m["name"] == "A4 Portrait" and abs(a[1] - 57) > .5:
        fails.append(f"A4 Portrait: free area bottom {a[1]}, expected 57 (above the title block)")
    for b in m["boxes"]:                                               # nothing on the master may cut the area
        if b[4] != "Hotspot" and b[0] < a[2] - .01 and b[2] > a[0] + .01 and b[1] < a[3] - .01 and b[3] > a[1] + .01 and b[:4] != m["frame"]:
            fails.append(f"{m['name']}: master element {b} cuts the free area {a}")
    pages, left = sheets.pack(views, a, others=[{"name": "A1 Landscape", "w": 700, "h": 500}])
    by = {v["name"]: v for v in views}
    seen = []
    for k, page in enumerate(pages):
        for p in page:
            v = by[p["name"]]
            seen.append(v)
            if p["x"] < a[0] - 1e-6 or p["y"] < a[1] - 1e-6 or p["x"] + v["w"] > a[2] + 1e-6 or p["y"] + v["h"] > a[3] + 1e-6:
                fails.append(f"{m['name']}: {p['name']} outside the area")
        for i, p in enumerate(page):
            for q in page[i + 1:]:
                pv, qv = by[p["name"]], by[q["name"]]
                if p["x"] < q["x"] + qv["w"] and q["x"] < p["x"] + pv["w"] and p["y"] < q["y"] + qv["h"] and q["y"] < p["y"] + pv["h"]:
                    fails.append(f"{m['name']}: {p['name']} overlaps {q['name']}")
        rows = {}
        for p in page:                                                 # floor line = bottom + floor; one per row of floor views
            v = by[p["name"]]
            if v["floor"] is not None:
                rows.setdefault(round(p["y"] + v["floor"], 3), []).append(p["name"])
        print(f"  {m['name']} page {k + 1}: {len(page)} views, floor lines {sorted(rows)}")
    if [rank[v["kind"]] for v in seen] != sorted(rank[v["kind"]] for v in seen):
        fails.append(f"{m['name']}: order of kinds not kept")
    if len(seen) + len(left) != len(views):
        fails.append(f"{m['name']}: {len(views) - len(seen) - len(left)} views lost")
    for n, why in left:
        print(f"  {m['name']}: {n}: {why}")
        if "scale" not in why and "master" not in why and "no listed" not in why:
            fails.append(f"{m['name']}: {n} left out without advice")
    print(f"{m['name']}: area {a}, {len(pages)} pages, {len(seen)} placed, {len(left)} left out")
# page rules and the arrangement as data (fdoc/pages.py)
a3 = next(m for m in masters if m["name"] == "A3 Landscape")
area = sheets.default_area(a3)
small = {n: {"name": n, "kind": k, "scale": 10, "w": 70.0, "h": 90.0, "floor": None if k == "plan" else 8.0}
         for n, k in (("Front", "elevation"), ("Back", "elevation"), ("Left", "elevation"), ("Section A", "section"))}
arr, left = pgs.auto(small, area, sheets.key(a3))
if any(len({small[p["name"]]["kind"] for p in pg}) > 1 for pg in arr["pages"]) or len(arr["pages"]) != 2:
    fails.append(f"3 elevations + 1 section share a page by default: {[[p['name'] for p in pg] for pg in arr['pages']]}")
mixed, _ = pgs.auto(small, area, sheets.key(a3), separate=False)
if len(mixed["pages"]) != 1:
    fails.append("separate=False should pack all 4 on one page")
two, _ = pgs.auto(small, area, sheets.key(a3), per_page=2, separate=False)
if [len(pg) for pg in two["pages"]] != [2, 2]:
    fails.append(f"2 per page not kept: {[len(pg) for pg in two['pages']]}")
if pgs.problems(arr, small, area):
    fails.append("automatic arrangement has problems")
hand = pgs.move(arr, "Back", 0, area[0] + 5, area[1] + 5)                               # by hand, far from where auto put it
hand = pgs.to_tray(hand, "Left")
hand = pgs.add_page(hand)
back = json.loads(json.dumps(hand))                                                      # save and reopen
again, notes = pgs.reconcile(back, small, area, sheets.key(a3))
pos = lambda a, n: next((p["x"], p["y"]) for pg in a["pages"] for p in pg if p["name"] == n)   # noqa: E731
if pos(again, "Back") != pos(hand, "Back") or again["tray"] != ["Left"] or len(again["pages"]) != len(hand["pages"]) or notes:
    fails.append(f"manual arrangement did not survive save and reopen: {notes}")
bigger = {**small, "Front": {**small["Front"], "w": 80.0}}
g, n2 = pgs.reconcile(back, {**bigger, "Right": {**small["Back"], "name": "Right"}}, (15, 15, 300, 282), "other")
if not g.get("stale") or "Right" not in g["tray"] or not any("changed size" in x for x in n2):
    fails.append(f"stale master, new view in the tray or changed size not noted: {n2}")
bad = pgs.move(arr, "Back", 0, area[0] + 1, area[1] + 1)
bad = pgs.move(bad, "Front", 0, area[0] + 10, area[1] + 10)
kinds = {k for _, k, *_ in pgs.problems(bad, small, area)}
out = pgs.problems(pgs.move(arr, "Back", 0, area[2] - 10, area[1]), small, area)
if "overlap" not in kinds or not any(k == "outside" for _, k, *_ in out):
    fails.append(f"overlap or outside not caught: {kinds}, {[k for _, k, *_ in out]}")
sn = pgs.snap(arr, small, area, 0, "Back", area[0] + 1.5, area[1] + 2)
if sn != (area[0], area[1]) and sn != (pgs.snap(arr, small, area, 0, "Back", *sn)):
    fails.append(f"snap: {sn}")
try:
    pgs.remove_page(arr, 0)
    fails.append("a page with drawings was deleted")
except ValueError:
    pass
print("pages: auto by kind, per page, save/reopen, overlap/outside checked")
# snapping, centring and even spacing in the page editor
A = (0, 0, 300, 200)
I = {n: {"name": n, "kind": "elevation", "scale": 10, "w": w, "h": h, "floor": f} for n, w, h, f in (("a", 60, 80, 5), ("b", 40, 60, 10), ("c", 50, 50, 0))}
one = {"pages": [[{"name": "a", "x": 20, "y": 100}]], "tray": ["b", "c"]}
near = lambda got, want: all(abs(p - q) < .01 for p, q in zip(got, want))                      # noqa: E731
for what, start, want in (("centre of the page", (131.5, 71.4), (130, 70)), ("6 mm beside, floor line", (87, 96), (86, 95)),
                          ("equal space beside a", (171, 95), (170, 95)), ("the edge distance of a repeated", (101.2, 95.5), (100, 95))):
    x, y, g = pgs.snap_guides(one, I, A, 0, "b", *start)
    if not near((x, y), want):
        fails.append(f"snap, {what}: {x}, {y} instead of {want} {g}")
two = {"pages": [[{"name": "a", "x": 0, "y": 100}, {"name": "b", "x": 70, "y": 95}, {"name": "c", "x": 3, "y": 10}]], "tray": []}
e = pgs.space_evenly(two, I, A, 0)
at = {p["name"]: (p["x"], p["y"]) for p in e["pages"][0]}
gap = (200 - 85 - 50) / 3                                      # rows: a and b (95 to 180), then c
if not (near(at["a"], (200 / 3, 200 - gap - 80)) and near(at["b"], (400 / 3 + 60, at["a"][1] - 5)) and near(at["c"], (125, gap))) or pgs.problems(e, I, A):
    fails.append(f"space evenly: {at}")
r = [pgs.rect(I, p) for p in pgs.centre(two, I, A, 0)["pages"][0]]
if not near((min(q[0] for q in r) + max(q[2] for q in r), min(q[1] for q in r) + max(q[3] for q in r)), (300, 200)):
    fails.append(f"centre: {r}")
d = pgs.drop_page(two, 0)
if d["pages"] or sorted(d["tray"]) != ["a", "b", "c"]:
    fails.append("a deleted page lost its drawings")
print("editor: snapping, centring, even spacing, page deletion checked")
print("FAIL" if fails else "ok", *fails, sep="\n")
sys.exit(bool(fails))
