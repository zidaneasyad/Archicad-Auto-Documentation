"""Acceptance check of the tidy-up engine on every saved sample. Opens no window and does not need Archicad.

Each view is arranged at several scales and text sizes, with the materials labelled and a long text on the twelve largest
parts. Fails when anything overlaps, or when a dimension or height differs from the model by more than 0.5 mm.
"""
import sys
import time
from bisect import bisect_left
import tkinter as tk
from tkinter import font
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fdoc import arrange, read                                         # noqa: E402
from fdoc.frame import SIDES, Model, Shown, View                       # noqa: E402

root = tk.Tk()
root.withdraw()
ruler = font.Font(family="Arial Narrow", size=-1000)
fails = overlaps = n = left = 0
t0 = time.time()
for name in read.samples():
    m = Model(read.load_sample(name)[0])
    views = [View(k, "elevation", d) for k, d in SIDES.items()] + [View.at_angle("Custom 35", 35), View("Plan low", "plan", cut=-m.suggest_cut(2))]
    h = m.plan_cut()
    views.append(View("Plan", "plan", cut=h and -h))
    (w, dp, _), y = m.size, m.suggest_cut(1)
    views.append(View.by_line("Short line", "section", (w * .3, y), (w * 1.1, y)))
    views += [View(f"A {f:.0%}", "section", (0, 1), m.size[1] * f + .013) for f in (.2, .5)]
    views += [View(f"B {f:.0%}", "section", (1, 0), m.size[0] * f + .013) for f in (.1, .5)]
    for p in (views[0], views[-1]):                           # an enlarged detail of an elevation and of a section
        g = Shown(m, p)
        d = View(f"Detail of {p.name}", p.kind, p.look, p.cut)
        a, b = (g.u1 - g.u0) * .3, (g.v1 - g.v0) * .25
        d.parent, d.box = p, (g.u0 - 5, g.v1 - b, g.u0 + a, g.v1 + 5)
        views.append(d)
    by = {}
    for i, p in enumerate(m.parts):
        by.setdefault(p["material"], []).append(i)
    big = sorted(range(len(m.parts)), key=lambda i: -(m.parts[i]["box"][0][1] - m.parts[i]["box"][0][0]) *
                 (m.parts[i]["box"][2][1] - m.parts[i]["box"][2][0]))[:12]
    labels = [{"text": k or "TBC", "parts": v, "inside": False} for k, v in by.items()]
    labels += [{"text": f"Drawer for refreshments {i}", "parts": [i], "inside": True} for i in big]
    for v in views:
        g = Shown(m, v)
        uv = [v.to_uvw(q) for p in m.parts for f in p["faces"] for lp in f for q in lp]
        uv += [(*q, 0) for line in g.cut_lines for q in line]             # where the cut meets a curve there is no corner
        edges = [sorted({round(q[k], 2) for q in uv} | {round(c["centre"][k] + s * c["r"], 2) for c in g.arcs for s in (-1, 0, 1)}
                        | {round((t[2] + t[3]) / 2, 2) for t in g.tubes if t[1] == k}) for k in (0, 1)]
        top = g.v1
        for scale in (5, 10, 20):
            for text in (2.0, 3.5):
                d = arrange.arrange(g, arrange.detail_scale(v.box, scale) if v.box else scale, labels,
                                    {"text_mm": text, "round": .5 if text > 3 else 1}, lambda s: ruler.measure(s) / 716 * text)
                n += 1
                left += len(d.left_out)
                wrong = list(d.clashes)
                for way, _, at in d.chains:
                    for x in at:
                        e = edges[way == "v"]
                        k = bisect_left(e, x - .5)
                        if k == len(e) or e[k] > x + .5:
                            wrong.append(f"{way} position {x:.1f} is no edge of the model")
                if v.kind != "plan" and not v.box and not any(t.kind == "level" and abs(float(t.text) - top) <= .8 for t in d.texts):
                    wrong.append(f"no height mark at the top, {top:.1f}")
                overlaps += bool(d.clashes)
                if wrong:
                    fails += 1
                    if fails <= 25:
                        print(f"{name} {v.name} 1:{scale} text {text}: {wrong[:3]}")
print(f"{n} drawings, {overlaps} with an overlap, {fails - overlaps} with a wrong position, {left} notes, {time.time() - t0:.0f} s")
sys.exit(bool(fails))
