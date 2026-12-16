"""Step 4, arrange: choose dimensions and labels for one view and place them so nothing overlaps.

Takes numbers, returns numbers: no Archicad, no window. Everything is in paper millimetres,
x to the right and y up, with 0,0 at the lower left corner of the object.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

CHAIN_FIRST, CHAIN_STEP = 8.0, 6.5        # distance from the object to the first chain, and between chains
GAP = 0.8                                 # smallest free space around a dimension text
LEVEL_ZONE, LEADER_RUN = 14.0, 6.0        # right of the object: height marks, then the slanted part of the leaders
MAIN, PART = 0.55, 0.18                   # an edge counts when it runs across this share of the object


@dataclass
class Text:
    x: float                               # centre
    y: float
    text: str
    kind: str                              # dimension, radius, level, label
    w: float = 0.0
    h: float = 0.0
    upright: bool = False                  # reads from the right, on height chains
    bad: bool = False

    @property
    def box(self):
        w, h = (self.h, self.w) if self.upright else (self.w, self.h)
        return self.x - w / 2, self.y - h / 2, self.x + w / 2, self.y + h / 2


@dataclass
class Line:
    a: tuple
    b: tuple
    kind: str                              # chain, extension, radius, leader, level
    bad: bool = False


@dataclass
class Drawing:
    scale: int
    size: tuple                            # object on paper
    texts: list = field(default_factory=list)
    lines: list = field(default_factory=list)
    ticks: list = field(default_factory=list)      # 45 degree slashes
    dots: list = field(default_factory=list)
    levels: list = field(default_factory=list)     # tip of each filled triangle
    left_out: list = field(default_factory=list)
    clashes: list = field(default_factory=list)
    chains: list = field(default_factory=list)     # for step 6: (direction, offset, positions in mm)
    arrows: list = field(default_factory=list)     # tip and direction of each radius arrow
    radii: list = field(default_factory=list)      # for step 6: (part, centre and radius in mm, text)

    @property
    def extent(self):
        b = [t.box for t in self.texts] + [(*map(min, zip(i.a, i.b)), *map(max, zip(i.a, i.b))) for i in self.lines]
        b.append((0, 0, *self.size))
        return min(q[0] for q in b), min(q[1] for q in b), max(q[2] for q in b), max(q[3] for q in b)


# ---- small geometry ---------------------------------------------------------------------------------------------
def _overlap(a, b, m=0.0):
    return a[0] < b[2] - m and b[0] < a[2] - m and a[1] < b[3] - m and b[1] < a[3] - m


def _hits(box, a, b, m=0.1):
    """Does the line a-b pass through the box?"""
    x0, y0, x1, y1 = box[0] + m, box[1] + m, box[2] - m, box[3] - m
    t0, t1 = 0.0, 1.0
    for p, d, lo, hi in ((a[0], b[0] - a[0], x0, x1), (a[1], b[1] - a[1], y0, y1)):
        if abs(d) < 1e-9:
            if p <= lo or p >= hi:
                return False
            continue
        s, e = sorted(((lo - p) / d, (hi - p) / d))
        t0, t1 = max(t0, s), min(t1, e)
    return t0 < t1


def _cross(a, b, c, d):
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(a, b, c) * side(a, b, d) < -1e-6 and side(c, d, a) * side(c, d, b) < -1e-6


def _on_top(a, b, c, d, tol=0.3):
    """Two lines in the same direction lying on each other, not just touching."""
    L = math.dist(a, b)
    if L < 1e-6:
        return False
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    t = []
    for p in (c, d):
        if abs((p[0] - a[0]) * -uy + (p[1] - a[1]) * ux) > tol:
            return False
        t.append((p[0] - a[0]) * ux + (p[1] - a[1]) * uy)
    return min(L, max(t)) - max(0, min(t)) > 0.5


# ---- dimensions -------------------------------------------------------------------------------------------------
def _bodies(shown, gap=60):
    """Pieces that stand apart in height, such as a cabinet and the shelf above it: [(u0, v0, u1, v1)], lowest first.
    Taken from the drawn lines, so the heights are exact."""
    out = []
    if shown.view.kind == "plan":
        return [(shown.u0, shown.v0, shown.u1, shown.v1)]
    for a, b in sorted(shown.lines + shown.cut_lines, key=lambda e: min(e[0][1], e[1][1])):
        box = [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]
        if out and box[1] <= out[-1][3] + gap:
            o = out[-1]
            out[-1] = [min(o[0], box[0]), o[1], max(o[2], box[2]), max(o[3], box[3])]
        else:
            out.append(box)
    return out


def _positions(shown, axis, body):
    """Where the long visible edges of a body are: [(position mm, share of the body they run across)]."""
    lo, hi = body[axis], body[axis + 2]
    across = body[3 - axis] - body[1 - axis] or 1
    hit = sorted((a[axis], math.dist(a, b)) for a, b in shown.lines + shown.cut_lines
                 if abs(a[axis] - b[axis]) < .5 and body[1] - 1 < a[1] < body[3] + 1)
    out = []
    for at, length in hit:
        if out and at - out[-1][0] < 1.0:
            out[-1][1] += length
        else:
            out.append([at, length])
    out = [(at, length / across) for at, length in out if at - lo > 1 and hi - at > 1]
    cut = [axis == 0 and o and abs(e - s) < 1 for o, e, s in zip(shown.open, (lo, hi), (shown.u0, shown.u1))]
    return [(lo, 9.0)] * (not cut[0]) + out + [(hi, 9.0)] * (not cut[1])          # where the view stops is no edge


def _thin(pos, s, wide, limit=8):
    """Remove the weakest positions until every number has room. The outer gaps may carry their number outside."""
    pos, gone = list(pos), []
    while len(pos) > 2:
        bad = []
        for i, (a, b) in enumerate(zip(pos, pos[1:])):
            gap, need = (b[0] - a[0]) * s, wide(f"{b[0] - a[0]:.0f}") + GAP
            if gap < need and not (i in (0, len(pos) - 2) and gap > 1.2):
                bad.append((gap - need, i))
        if not bad:
            if len(pos) <= limit:
                break
            k = min(range(1, len(pos) - 1), key=lambda j: pos[j][1])
        else:
            i = min(bad)[1]
            k = min((j for j in (i, i + 1) if 0 < j < len(pos) - 1), key=lambda j: pos[j][1])
        gone.append((min(pos[k][0] - pos[k - 1][0], pos[k + 1][0] - pos[k][0]), pos[k][0]))
        del pos[k]
    return pos, gone


def _tiers(d, shown, axis, body, s, wide, already):
    """Up to three chains for one direction: parts, main divisions, overall. Repeats are dropped."""
    every = _positions(shown, axis, body)
    if len(every) < 2:
        d.left_out.append("widths: the line is too short to show two edges")
        return []
    parts, gone = _thin([p for p in every if p[1] >= PART], s, wide)
    if len(parts) < 2:
        return []
    small = sorted({round(g) for g, _ in gone})
    if small:
        d.left_out.append(f"{len(gone)} {('width', 'height')[axis]} position(s): too close together for text at 1:{d.scale} "
                          f"(gaps of {', '.join(map(str, small[:6]))} mm)")
    kept = []
    for k, t in enumerate([parts, [p for p in parts if p[1] >= MAIN]]):
        sig = (axis, tuple(round(b[0] - a[0]) for a, b in zip(t, t[1:])))
        if len(t) < 3 or sig in already or (k and len(t) > .7 * len(parts)):
            continue                                          # only the overall size, another view, or the chain before
        already.add(sig)
        kept.append(t)
        total, shown_sum = round(t[-1][0] - t[0][0]), sum(sig[1])
        if total != shown_sum:
            d.left_out.append(f"rounding: the {('width', 'height')[axis]} parts add up to {shown_sum}, the overall size is {total}")
    if axis == 0 and any(shown.open):
        d.left_out.append("cropped by the length of its line: no overall width")
        return kept or [[parts[0], parts[-1]]]
    return kept + [[parts[0], parts[-1]]]


def _chain_set(d, tiers, axis, origin, base, way, style, wide):
    """Draw chains one after the other, away from `base` in the direction `way` (+1 or -1)."""
    s, th = 1 / d.scale, style["text_mm"]
    pt = (lambda q, off: (base + way * off, q)) if axis else (lambda q, off: (q, base + way * off))    # noqa: E731
    for k, t in enumerate(tiers):
        off = CHAIN_FIRST + CHAIN_STEP * k
        p = [(q[0] - origin) * s for q in t]
        d.lines.append(Line(pt(p[0], off), pt(p[-1], off), "chain"))
        d.chains.append(("v" if axis else "h", base + way * off, [q[0] for q in t]))
        start = off - CHAIN_STEP + 1.2 if k else 2.0          # the extension line starts after the chain before it
        for q in p:
            d.ticks.append(pt(q, off))
            d.lines.append(Line(pt(q, start), pt(q, off + 1.2), "extension"))
        for i, (a, b) in enumerate(zip(t, t[1:])):
            num = f"{b[0] - a[0]:.0f}"
            w, mid = wide(num), (p[i] + p[i + 1]) / 2
            if p[i + 1] - p[i] < w + GAP:                     # too tight: outside the chain
                mid = p[i] - w / 2 - .9 if i == 0 else p[i + 1] + w / 2 + .9
            x, y = pt(mid, off)
            lift = th / 2 + .6                                # text stands above its line; left of it on height chains
            d.texts.append(Text(x - lift if axis else x, y if axis else y + lift, num, "dimension", w, th, upright=bool(axis)))


def _chains(d, shown, style, wide, already):
    s, th, bodies = 1 / d.scale, style["text_mm"], _bodies(shown)
    whole = (shown.u0, shown.v0, shown.u1, shown.v1)
    _chain_set(d, _tiers(d, shown, 1, whole, s, wide, already), 1, shown.v0, 0.0, -1, style, wide)
    for i, b in enumerate(bodies):                            # widths: above each body, below when there is no room
        tiers = _tiers(d, shown, 0, b, s, wide, already)
        if not tiers:
            continue
        room = (bodies[i + 1][1] - b[3]) * s if i + 1 < len(bodies) else math.inf
        fits = [t for t in (tiers, tiers[-1:]) if CHAIN_FIRST + CHAIN_STEP * (len(t) - 1) + th + 1.6 < room]
        if fits and (len(fits[0]) == len(tiers) or i):
            if len(fits[0]) < len(tiers):
                d.left_out.append("inner widths of a body: no room between it and the body above")
            _chain_set(d, fits[0], 0, shown.u0, (b[3] - shown.v0) * s, 1, style, wide)
        elif i == 0:
            _chain_set(d, tiers, 0, shown.u0, (b[1] - shown.v0) * s, -1, style, wide)
        else:
            d.left_out.append("widths of a body: no room between it and the body above")


def _levels(d, shown, style, wide):
    """A height mark on top of every separate body: the worktop, and the shelf above it."""
    W, th = d.size[0], style["text_mm"]
    for b in _bodies(shown):
        y = (b[3] - shown.v0) / d.scale
        d.lines.append(Line((W + 1.5, y), (W + 9.5, y), "level"))
        d.levels.append((W + 5.5, y))
        d.texts.append(Text(W + 5.5, y + 2.2 + th / 2 + .5, f"{b[3]:.0f}", "level", wide(f"{b[3]:.0f}"), th))


# ---- radii ------------------------------------------------------------------------------------------------------
def _radii(d, shown, style, wide, ink, limit=6):
    """One dimension for each different radius, with how often it occurs. The line points at the centre.
    A corner of several layers has several arcs round one centre: only the outer one gets a dimension."""
    s, th, W = 1 / d.scale, style["text_mm"], d.size[0]
    by, outer, inner = {}, [], set()
    for a in sorted(shown.arcs, key=lambda a: -a["r"]):
        if any(math.dist(a["centre"], b["centre"]) < 3 for b in outer):
            inner.add(str(int(a['r'] + .505)))
        else:
            outer.append(a)
            by.setdefault(str(int(a['r'] + .505)), []).append(a)
    if inner - set(by):
        d.left_out.append(f"inner radius {', '.join(sorted(inner - set(by), key=float))}: same corner as a larger one")
    small = sorted((k for k in by if float(k) * s < .8), key=float)
    if small:
        d.left_out.append(f"radius {', '.join(small[:8])}: too small to point at on 1:{d.scale}")
    order = sorted((k for k in by if k not in small), key=lambda k: (-len(by[k]), -float(k)))
    if order[limit:]:
        d.left_out.append(f"radius {', '.join(order[limit:][:8])}: more than {limit} different radii in one view")
    for num in order[:limit]:
        n = len(by[num])
        text = f"{n}x R{num}" if n > 1 else f"R{num}"
        w, best = wide(text), None
        tries = [(L, way, a, t) for L in (5, 7, 10, 14, 19) for way in (1, -1) for a in by[num][:8] for t in a["angles"][::2]]
        for L, way, a, t in tries:
            x, y, r = math.cos(t), math.sin(t), a["r"] * s
            if way < 0 and L > r * .9:
                continue                                      # inside the curve the line must end before the centre
            tip = (a["centre"][0] - shown.u0) * s + r * x, (a["centre"][1] - shown.v0) * s + r * y
            end = tip[0] + way * L * x, tip[1] + way * L * y
            box = Text(end[0] + math.copysign(w / 2 + .6, way * x), end[1], text, "radius", w, th)
            b = box.box
            pad = (b[0] - .4, b[1] - .4, b[2] + .4, b[3] + .4)
            if b[2] > W + LEVEL_ZONE - .5 or any(_overlap(pad, q.box) or _hits(q.box, tip, end) for q in d.texts):
                continue
            if any(_hits(pad, q.a, q.b) or _cross(tip, end, q.a, q.b) or _on_top(tip, end, q.a, q.b) for q in d.lines):
                continue
            x0, y0, x1, y1 = min(tip[0], pad[0]), min(tip[1], pad[1]), max(tip[0], pad[2]), max(tip[1], pad[3])
            near = [e for e in ink if min(e[0][0], e[1][0]) < x1 and max(e[0][0], e[1][0]) > x0
                    and min(e[0][1], e[1][1]) < y1 and max(e[0][1], e[1][1]) > y0]
            if any(_hits(pad, *e) or _on_top(tip, end, *e) for e in near):
                continue
            c = sum(_cross(tip, end, *e) for e in near) + L * .1
            if best is None or c < best[0]:
                best = c, box, tip, end, (way * x, way * y), a
            if best[0] <= L * .1:
                break                                         # nothing crossed; longer lines cannot be better
        if not best:
            d.left_out.append(f"radius {num}: no free place for its text")
            continue
        _, box, tip, end, way, a = best
        d.texts.append(box)
        d.lines.append(Line(tip, end, "radius"))
        d.arrows.append((tip, way))
        d.radii.append((a["part"], a["centre"], a["r"], text))


# ---- labels -----------------------------------------------------------------------------------------------------
def _boxes(shown):
    """Visible outline of each part, from the cells it covers."""
    out = {}
    for i, cells in shown.seen.items():
        us, vs = [c % shown.nu for c in cells], [c // shown.nu for c in cells]
        out[i] = (shown.u0 + min(us) * shown.cell, shown.v0 + min(vs) * shown.cell,
                  shown.u0 + (max(us) + 1) * shown.cell, shown.v0 + (max(vs) + 1) * shown.cell)
    return out


def wrap(text, n=20):
    rows = []
    for para in text.split("\n"):
        row = ""
        for w in para.split():
            if row and len(row) + len(w) >= n:
                rows.append(row)
                row = w
            else:
                row = f"{row} {w}".strip()
        rows.append(row)
    return "\n".join(rows)


def _sized(text, kind, style, wide):
    rows = text.split("\n")
    return Text(0, 0, text, kind, max(wide(r) for r in rows), style["text_mm"] * (1 + 1.6 * (len(rows) - 1)))


def _ink(d, shown):
    f = lambda p: ((p[0] - shown.u0) / d.scale, (p[1] - shown.v0) / d.scale)                           # noqa: E731
    return [(f(a), f(b)) for a, b in shown.lines + shown.cut_lines]


def _anchors(d, shown, parts, n=40):
    """Points well inside the visible area of these parts, the ones nearest to the right-hand side first."""
    cell, mine = shown.cell / d.scale, set(parts)
    r = max(1, int(0.5 / cell))
    good = []
    for i in parts:
        cells = shown.seen.get(i, [])
        for c in cells[::max(1, len(cells) // 900) | 1]:         # an odd step, so it does not follow the columns
            x, y = c % shown.nu, c // shown.nu
            if all(0 <= x + a < shown.nu and 0 <= y + b < shown.nv and shown.owner[(y + b) * shown.nu + x + a] in mine
                   for a, b in ((r, 0), (-r, 0), (0, r), (0, -r))):
                good.append(((x + .5) * cell, (y + .5) * cell))
    if not good:
        return []
    right = max(g[0] for g in good)
    mid = sum(g[1] for g in good) / len(good)
    good.sort(key=lambda g: (round((right - g[0]) / 3), abs(g[1] - mid)))
    return good[::max(1, len(good) // n)]


def _labels(d, shown, labels, style, wide, ink):
    """Inside its part when there is clear space, otherwise on the right with a leader."""
    boxes, outside = _boxes(shown), []
    for lab in labels:
        ids = [i for i in lab["parts"] if len(shown.seen.get(i, ())) > 12]      # a sliver is not worth a label
        if not ids or not lab["text"]:
            continue
        text = lab["text"].upper()
        if lab.get("inside") and _place_inside(d, shown, boxes[ids[0]], text, style, wide, ink, ids[0]):
            continue
        pts = _anchors(d, shown, ids)
        if pts:
            outside.append([pts, _sized(wrap(text), "label", style, wide)])
        else:
            d.left_out.append(f"label {text!r}: its part shows too thin here to point at")
    W, th = d.size[0], style["text_mm"]
    x_run, x_text = W + LEVEL_ZONE, W + LEVEL_ZONE + LEADER_RUN
    taken, chosen = [t.box for t in d.texts], []
    reach = [(e, max(e[0][0], e[1][0]), min(e[0][1], e[1][1]) - .3, max(e[0][1], e[1][1]) + .3) for e in ink]
    for pts, t in outside:                                    # a leader runs along no edge and through no text
        def cost(p):
            run = (p, (x_run, p[1]))
            near = [e for e, x, lo, hi in reach if lo <= p[1] <= hi and x > p[0]]        # the run is horizontal
            never = (sum(_on_top(*run, *e) for e in near) + sum(_hits(b, *run) for b in taken)
                     + sum(_on_top(*run, i.a, i.b, 1.0) or (i.kind == "radius" and _cross(*run, i.a, i.b)) for i in d.lines) + sum(abs(q[1] - p[1]) < 0.8 for q, _ in chosen))
            return never, sum(_cross(*run, *e) for e in near) * .6 + (W - p[0]) * .05        # crossing is only less nice
        p = min(pts, key=cost)
        if cost(p)[0]:
            d.left_out.append(f"label {' '.join(t.text.split())!r}: no free line for its leader")
            continue
        chosen.append((p, t))
    chosen.sort(key=lambda c: c[0][1])
    ys = [c[0][1] for c in chosen]
    for _ in range(200):                                      # push apart; the order stays, so leaders cannot cross
        moved = False
        for i in range(len(ys) - 1):
            need = (chosen[i][1].h + chosen[i + 1][1].h) / 2 + th * .9 - (ys[i + 1] - ys[i])
            if need > 1e-3:
                ys[i] -= need / 2
                ys[i + 1] += need / 2
                moved = True
        if not moved:
            break
    for (p, t), y in zip(chosen, ys):
        t.x, t.y = x_text + 1 + t.w / 2, y
        d.texts.append(t)
        d.dots.append(p)
        d.lines.append(Line(p, (x_run, p[1]), "leader"))
        d.lines.append(Line((x_run, p[1]), (x_text, y), "leader"))


def _place_inside(d, shown, box, text, style, wide, ink, part):
    x0, y0, x1, y1 = ((box[k] - (shown.u0, shown.v0)[k % 2]) / d.scale for k in range(4))
    cell = shown.cell / d.scale
    for n in (99, 28, 20, 14):
        t = _sized(wrap(text, n), "label", style, wide)
        if t.w + 2 > x1 - x0 or t.h + 2 > y1 - y0:
            continue
        for fy in (.5, .6, .4, .7, .3, .8, .2):
            for fx in (.5, .4, .6):
                t.x = min(max(x0 + fx * (x1 - x0), x0 + t.w / 2 + 1), x1 - t.w / 2 - 1)
                t.y = min(max(y0 + fy * (y1 - y0), y0 + t.h / 2 + 1), y1 - t.h / 2 - 1)
                b = t.box
                room = (b[0] - .6, b[1] - .6, b[2] + .6, b[3] + .6)
                if any(_hits(room, *e) for e in ink) or any(_hits(room, q.a, q.b) for q in d.lines) or any(_overlap(room, q.box) for q in d.texts):
                    continue
                if shown.owner[int(t.y / cell) * shown.nu + int(t.x / cell)] == part:
                    d.texts.append(t)
                    return True
    return False


# ---- check ------------------------------------------------------------------------------------------------------
def check(d, ink):
    """Every text against every text and line, every line against every other. Marks what is wrong."""
    def bad(what, *items):
        d.clashes.append(what)
        for i in items:
            i.bad = True
    for i, t in enumerate(d.texts):
        for u in d.texts[i + 1:]:
            if _overlap(t.box, u.box):
                bad(f"text {t.text!r} on text {u.text!r}", t, u)
        for q in d.lines:
            if _hits(t.box, q.a, q.b):
                bad(f"{q.kind} line through {t.text!r}", t, q)
        if any(_hits(t.box, *e) for e in ink):
            bad(f"part edge through {t.text!r}", t)
    for i, p in enumerate(d.lines):
        for q in d.lines[i + 1:]:
            if _on_top(p.a, p.b, q.a, q.b, .2):
                bad(f"{p.kind} line on {q.kind} line", p, q)
            elif {"leader", "radius"} & {p.kind, q.kind} and _cross(p.a, p.b, q.a, q.b):
                bad(f"{p.kind} line crosses {q.kind} line", p, q)
        if p.kind in ("leader", "radius") and any(_on_top(p.a, p.b, *e, .15) for e in ink):
            bad(f"{p.kind} line runs along a part edge", p)


def arrange(shown, scale, labels, style, wide, already=None) -> Drawing:
    """wide(text) gives the printed width in mm. `already` collects the chains of earlier views, to avoid repeats."""
    d = Drawing(scale, ((shown.u1 - shown.u0) / scale, (shown.v1 - shown.v0) / scale))
    ink = _ink(d, shown)
    _chains(d, shown, style, wide, set() if already is None else already)
    if shown.view.kind != "plan":
        _levels(d, shown, style, wide)
    _radii(d, shown, style, wide, ink)
    _labels(d, shown, sorted(labels, key=lambda q: not q.get("inside")), style, wide, ink)
    check(d, ink)
    return d


def best_scale(size, choices=(1, 2, 5, 10, 20, 25, 50)) -> int:
    """Largest scale at which one view with its dimensions fits on half an A3 sheet."""
    return next((s for s in choices if max(size[0], size[1]) / s <= 140 and size[2] / s <= 205), choices[-1])
