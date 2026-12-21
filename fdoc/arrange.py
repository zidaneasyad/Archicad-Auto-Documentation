"""Step 4, arrange: choose dimensions and labels for one view and place them so nothing overlaps.

Takes numbers, returns numbers: no Archicad, no window. Everything is in paper millimetres,
x to the right and y up, with 0,0 at the lower left corner of the object.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

CHAIN_FIRST, CHAIN_STEP = 8.0, 6.5        # distance from the object to the first chain, and between chains
GAP = 0.8                                 # smallest free space around a dimension text
FIT = 1.6                                 # room Archicad needs besides the number to keep it between its slashes
LEVEL_ZONE, LEADER_RUN = 14.0, 6.0        # right of the object: height marks, then the slanted part of the leaders
MAIN, PART = 0.55, 0.18                   # an edge counts when it runs across this share of the object
OUTLINE = 0.10                            # an edge of the silhouette counts sooner: nothing else shows that size
TICK, DOT, ARROW = 0.75, 0.5, 1.8         # half a slash, a label dot, a radius arrow
RADIUS = 2.0                              # a smaller arc is shorter than its own arrow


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
    axes: list = field(default_factory=list)       # centre lines of tubes
    angles: list = field(default_factory=list)     # for step 6: (corner, two directions in degrees, radius, text)
    labels: list = field(default_factory=list)     # for step 6: {part, text, at (text centre), dot, mid, end (leader)}
    radii: list = field(default_factory=list)      # for step 6: (part, centre and radius in mm, text, arc, tip, line end on paper)

    @property
    def extent(self):
        b = [t.box for t in self.texts] + [(*map(min, zip(i.a, i.b)), *map(max, zip(i.a, i.b))) for i in self.lines]
        b.append((0, 0, *self.size))
        return min(q[0] for q in b), min(q[1] for q in b), max(q[2] for q in b), max(q[3] for q in b)


def number(x, style):
    """Rounded the way the user chose: whole, half or tenth of a millimetre."""
    step = style.get("round", 1)
    return f"{math.floor(x / step + .5 + 1e-6) * step:.1f}".removesuffix(".0")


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
    """Where the edges of a body are: [(position mm, share of the body they run across)]."""
    lo, hi = body[axis], body[axis + 2]
    across, o = body[3 - axis] - body[1 - axis] or 1, 1.3 * shown.cell
    hit = []
    for a, b in shown.lines + shown.cut_lines:
        step, L = abs(a[axis] - b[axis]), math.dist(a, b)
        if (step < .5 or (step < 2.5 and step < .01 * L)) and body[1] - 1 < a[1] < body[3] + 1:      # nearly level counts as level
            x, m = max(a[axis], b[axis]) if step >= .5 else a[axis], (a[1 - axis] + b[1 - axis]) / 2
            free = any(math.isinf(shown.at(*((x + q, m) if axis == 0 else (m, x + q)))) for q in (o, -o))
            hit.append((shown.exact(axis, x), *sorted((a[1 - axis], b[1 - axis])), free))
    groups = []
    for h in sorted(hit):
        if groups and h[0] - groups[-1][0][0] < 1.0:
            groups[-1].append(h)
        else:
            groups.append([h])
    out = []
    for g in groups:
        at, length, end = max(g, key=lambda h: h[2] - h[1])[0], 0.0, -math.inf
        for _, p, q, _ in sorted(g, key=lambda h: h[1]):      # edges behind each other count once
            length += max(0, q - max(p, end))
            end = max(end, q)
        for c in shown.arcs:                                  # a rounded corner still belongs to its edge
            for s in (1, -1):
                if abs(c["centre"][axis] + s * c["r"] - at) < 1:
                    to = (0 if s > 0 else math.pi) if axis == 0 else s * math.pi / 2
                    if any(abs((t - to + math.pi) % (2 * math.pi) - math.pi) < .45 for t in c["angles"]):
                        length += c["r"]
        share = min(length / across, 1.0)
        if share < PART and any(h[3] for h in g) and length >= OUTLINE * across:
            share = PART
        out.append((at, share))
    for c in shown.arcs:                                      # a wide bend: where the straight part ends
        if c["r"] >= max(60, .08 * max(body[2] - body[0], body[3] - body[1])):
            for s in (1, -1):
                to = s * math.pi / 2 if axis == 0 else (0 if s > 0 else math.pi)
                if min(abs((t - to + math.pi) % (2 * math.pi) - math.pi) for t in (c["angles"][0], c["angles"][-1])) < .3:
                    out.append((c["centre"][axis], PART))
    for _, k, p, q, f, t in shown.tubes:
        if k == axis and min(abs(p - lo), abs(q - hi)) > 1 and (t - f) / across >= PART:
            rest = [e for e in out if not p - .6 < e[0] < q + .6 or e[1] > (t - f) / across + .15]
            if len(rest) < len(out):
                out = rest + [((p + q) / 2, (t - f) / across)]
    ends = [shown.exact(axis, lo, -1), shown.exact(axis, hi, 1)]
    out = sorted((at, share) for at, share in out if at - lo > 1 and hi - at > 1)
    out = [e for i, e in enumerate(out) if not i or e[0] - out[i - 1][0] > .5]
    at0, at1 = ((shown.u0, shown.u1), (shown.v0, shown.v1))[axis]
    cut = shown.open[axis][0] and abs(lo - at0) < 1, shown.open[axis][1] and abs(hi - at1) < 1
    return [(ends[0], 9.0)] * (not cut[0]) + out + [(ends[1], 9.0)] * (not cut[1])      # where the view stops is no edge


def _thin(pos, s, wide, style, limit=8):
    """Remove the weakest positions until every number has room. The outer gaps may carry their number outside."""
    pos, gone = list(pos), []
    while len(pos) > 2:
        bad = []
        for i, (a, b) in enumerate(zip(pos, pos[1:])):
            gap, need = (b[0] - a[0]) * s, wide(number(b[0] - a[0], style)) + FIT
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


def _tiers(d, shown, axis, body, s, wide, style, already):
    """Up to three chains for one direction: parts, main divisions, overall. Repeats are dropped."""
    what, every = ("width", "height")[axis], _positions(shown, axis, body)
    if len(every) < 2:
        d.left_out.append(f"{what}s: the view is too small to show two edges")
        return []
    parts, gone = _thin([p for p in every if p[1] >= PART], s, wide, style)
    if len(parts) < 2:
        return []
    small = sorted({round(g) for g, _ in gone})
    if small:
        d.left_out.append(f"{len(gone)} {what} position(s): too close together for text at 1:{d.scale} "
                          f"(gaps of {', '.join(map(str, small[:6]))} mm); a detail can show them")
    kept = []
    for k, t in enumerate([parts, [p for p in parts if p[1] >= MAIN]]):
        sig = (axis, tuple(round(b[0] - a[0]) for a, b in zip(t, t[1:])))
        if len(t) < 3 or sig in already or (k and len(t) > .7 * len(parts)):
            continue                                          # only the overall size, another view, or the chain before
        already.add(sig)
        kept.append(t)
        total, added = (float(number(x, style)) for x in (t[-1][0] - t[0][0], sum(float(number(b[0] - a[0], style)) for a, b in zip(t, t[1:]))))
        if abs(total - added) > .01:
            d.left_out.append(f"rounding: the {what} parts add up to {added:g}, the overall size is {total:g}; a finer rounding can solve it")
    if any(shown.open[axis]):
        d.left_out.append(f"cropped view: no overall {what}")
        return kept or [[parts[0], parts[-1]]]
    return kept + [[parts[0], parts[-1]]]


def _chain_set(d, tiers, axis, origin, base, way, style, wide):
    """Draw chains one after the other, away from `base` in the direction `way` (+1 or -1)."""
    s = 1 / d.scale
    pt = (lambda q, off: (base + way * off, q)) if axis else (lambda q, off: (q, base + way * off))    # noqa: E731
    for k, t in enumerate(tiers):
        off, t = CHAIN_FIRST + CHAIN_STEP * k, list(t)
        while len(t) > 2:                                     # an outer number beside the chain must not land on another chain
            hit = [q for q in _chain(t, axis, origin, base + way * off, s, style, wide)[2]
                   if any(_hits(q.box, i.a, i.b) for i in d.lines) or any(_overlap(q.box, i.box) for i in d.texts)]
            if not hit:
                break
            j = min((1, len(t) - 2), key=lambda j: abs(pt((t[0 if j == 1 else -1][0] - origin) * s, off)[axis] - (hit[0].x, hit[0].y)[axis]))
            d.left_out.append(f"{('width', 'height')[axis]} {number(min(t[j][0] - t[j - 1][0], t[j + 1][0] - t[j][0]), style)}: no room for its number")
            del t[j]
        if len(t) == 2 and k + 1 < len(tiers):
            continue                                          # that is the overall size, which follows anyway
        start = off - CHAIN_STEP + 1.2 if k else 2.0          # the extension line starts after the chain before it
        for q in t:
            y = (q[0] - origin) * s
            d.lines.append(Line(pt(y, start), pt(y, off + 1.2), "extension"))
        _add(d, *_chain(t, axis, origin, base + way * off, s, style, wide))
        d.chains.append(("v" if axis else "h", base + way * off, [q[0] for q in t]))


def _chain(t, axis, origin, at, s, style, wide):
    """One dimension line: (lines, slashes, texts)."""
    pt = (lambda q: (at, q)) if axis else (lambda q: (q, at))                                           # noqa: E731
    p, th, texts = [(q[0] - origin) * s for q in t], style["text_mm"], []
    lift = th / 2 + TICK + .15                                # text stands clear of the slashes; left of the line on height chains
    for i, (a, b) in enumerate(zip(t, t[1:])):
        num = number(b[0] - a[0], style)
        w, mid = wide(num), (p[i] + p[i + 1]) / 2
        if p[i + 1] - p[i] < w + FIT - 1e-6:                  # too tight: outside the chain
            mid = p[i] - w / 2 - .9 if i == 0 else p[i + 1] + w / 2 + .9
        x, y = pt(mid)
        texts.append(Text(x - lift if axis else x, y if axis else y + lift, num, "dimension", w, th, upright=bool(axis)))
    return [Line(pt(p[0]), pt(p[-1]), "chain")], [pt(q) for q in p], texts


def _add(d, lines, ticks, texts):
    d.lines += lines
    d.ticks += ticks
    d.texts += texts


def stacks(shown, least=3, apart=60):
    """Short level edges above each other, such as the shelves of one unit beside others: [(u0, u1, [(height, length)])]."""
    W, groups = shown.u1 - shown.u0, []
    for a, b in shown.lines + shown.cut_lines:
        L, m = abs(a[0] - b[0]), (a[0] + b[0]) / 2
        if abs(a[1] - b[1]) < .5 and 100 <= L <= MAIN * W:
            g = next((g for g in groups if abs(g["m"] - m) < 5 and abs(g["L"] - L) < .3 * g["L"]), None)
            if not g:
                groups.append(g := {"m": m, "L": L, "v": []})
            g["L"] = max(g["L"], L)
            g["v"].append((shown.exact(1, a[1]), L))
    out = []
    for g in groups:
        v, steps = sorted(g["v"]), []
        for at, _ in v:
            if not steps or at - steps[-1] >= apart:
                steps.append(at)
        if len(steps) >= least:
            out.append((g["m"] - g["L"] / 2, g["m"] + g["L"] / 2, v))
    return sorted(out, key=lambda g: -len(g[2]))


def _stacks(d, shown, style, wide, ink, already):
    """Heights inside such a unit, on a chain that stands in the unit itself."""
    s = 1 / d.scale
    known = [x for way, _, at in d.chains if way == "v" for x in at]
    for u0, u1, v in stacks(shown)[:3]:
        pos = []
        for at, L in v:
            if pos and at - pos[-1][0] < 1:
                pos[-1] = (pos[-1][0], max(pos[-1][1], L))
            else:
                pos.append((at, L))
        if sum(all(abs(at - k) > 1 for k in known) for at, _ in pos) < 2:
            continue
        t, _ = _thin([(pos[0][0], 1e9), *pos[1:-1], (pos[-1][0], 1e9)], s, wide, style, limit=12)
        sig = ("unit", tuple(round(b[0] - a[0]) for a, b in zip(t, t[1:])))
        if len(t) < 3 or sig in already:
            continue
        for f in (.2, .8, .35, .65, .5, .12, .88):
            x = (u0 + f * (u1 - u0) - shown.u0) * s
            lines, ticks, texts = _chain(t, 1, shown.v0, x, s, style, wide)
            q = lines[0]
            if not any(_on_top(q.a, q.b, *e) for e in ink) and not any(
                    any(_hits(b.box, *e) for e in ink) or any(_overlap(b.box, o.box) for o in d.texts)
                    or any(_hits(b.box, o.a, o.b) for o in d.lines) for b in texts):
                _add(d, lines, ticks, texts)
                d.chains.append(("v", x, [p[0] for p in t]))
                already.add(sig)
                break
        else:
            d.left_out.append(f"heights of the unit {number(u1 - u0, style)} wide: no free place for a chain inside it")


def _chains(d, shown, style, wide, already):
    s, th, bodies = 1 / d.scale, style["text_mm"], _bodies(shown)
    whole = (shown.u0, shown.v0, shown.u1, shown.v1)
    note = len(d.left_out)
    up = _tiers(d, shown, 1, whole, s, wide, style, already)
    across = [_tiers(d, shown, 0, b, s, wide, style, already) for b in bodies]
    if all(len(t) == 1 and len(t[0]) == 2 for t in [up, *across]):       # only overall sizes left: better to repeat than to say nothing
        del d.left_out[note:]
        up = _tiers(d, shown, 1, whole, s, wide, style, set())
        across = [_tiers(d, shown, 0, b, s, wide, style, set()) for b in bodies]
    _chain_set(d, up, 1, shown.v0, 0.0, -1, style, wide)
    for i, (b, tiers) in enumerate(zip(bodies, across)):      # widths: above each body, below when there is no room
        if not tiers:
            continue
        room = (bodies[i + 1][1] - b[3]) * s if i + 1 < len(bodies) else math.inf
        fits = [t for t in (tiers, tiers[-1:]) if CHAIN_FIRST + CHAIN_STEP * (len(t) - 1) + th + 1.9 < room]
        if fits and (len(fits[0]) == len(tiers) or i):
            if len(fits[0]) < len(tiers):
                d.left_out.append("inner widths of a body: no room between it and the body above")
            _chain_set(d, fits[0], 0, shown.u0, (b[3] - shown.v0) * s, 1, style, wide)
        elif i == 0:
            _chain_set(d, tiers, 0, shown.u0, (b[1] - shown.v0) * s, -1, style, wide)
        else:
            d.left_out.append("widths of a body: no room between it and the body above")


def _levels(d, shown, style, wide):
    """A height mark on top of every separate body, and one at the bottom when that is not at zero."""
    W, th, at = d.size[0], style["text_mm"], []
    for b in _bodies(shown):
        if not (shown.open[1][1] and abs(b[3] - shown.v1) < 1):
            at.append(shown.exact(1, b[3], 1))
    base = shown.exact(1, shown.v0, -1)
    if abs(base) > 1 and not shown.open[1][0] and all(abs(x - base) / d.scale > th + 4 for x in at):
        at.append(base)
    for z in at:
        y, t = (z - shown.v0) / d.scale, number(z, style)
        d.lines.append(Line((W + 1.5, y), (W + 9.5, y), "level"))
        d.levels.append((W + 5.5, y))
        d.texts.append(Text(W + max(5.5, 1.5 + wide(t) / 2), y + 2.2 + th / 2 + .5, t, "level", wide(t), th))


# ---- angles -----------------------------------------------------------------------------------------------------
def _clear(d, box, lines, ink, pad=.4):
    """Is there room for a text and the lines that come with it? Lines may cross part edges, but nothing else."""
    b = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
    ticks = [(x - r, y - r, x + r, y + r) for q, r in ((d.ticks, TICK), (d.dots, DOT)) for x, y in q]
    return not (any(_overlap(b, q.box) for q in d.texts) or any(_overlap(b, q) for q in ticks)
                or any(_hits(b, q.a, q.b) for q in d.lines) or any(_hits(b, *e) for e in ink)
                or any(_hits(q.box, *e) for q in d.texts for e in lines)
                or any(_cross(*e, q.a, q.b) or _on_top(*e, q.a, q.b) for q in d.lines for e in lines)
                or any(math.dist(p, q) < ARROW + .5 for p, _ in d.arrows for e in lines for q in e))


def _angles(d, shown, style, wide, ink, limit=4):
    """Long sloping edges: the angle to the upright or the level, whichever is nearer. Each angle once."""
    s, th, big = 1 / d.scale, style["text_mm"], max(shown.u1 - shown.u0, shown.v1 - shown.v0)
    long, by = max(.15 * big, 12 * d.scale), {}
    for a, b in shown.lines + shown.cut_lines:
        L = math.dist(a, b)
        t = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90
        off = min(t, 90 - t)
        if L >= long and off > .6:                            # the two sides of a tapering part share one angle
            by.setdefault(next((k for k in by if abs(k - off) < 1.5), off), []).append((L, a, b))
    done = 0
    for off, edges in sorted(by.items(), key=lambda q: -max(e[0] for e in q[1])):
        text, best = f"{off:.0f}\u00b0" if off >= 1 else f"{off:.1f}\u00b0", None
        w = wide(text)
        for L, a, b in sorted(edges, reverse=True)[:4] if done < limit else []:
            a, b = (tuple((x - y) * s for x, y in zip(q, (shown.u0, shown.v0))) for q in (a, b))
            for p, q in ((a, b), (b, a)):
                e = math.atan2(q[1] - p[1], q[0] - p[0])
                r = round(e / (math.pi / 2)) * math.pi / 2
                for R in (9, 12, 16, 21, 27, 34):
                    if R > L * s * .95:
                        break
                    ray = (p, (p[0] + (R + 1.5) * math.cos(r), p[1] + (R + 1.5) * math.sin(r)))
                    arc = [(p[0] + R * math.cos(r + (e - r) * k / 8), p[1] + R * math.sin(r + (e - r) * k / 8)) for k in range(9)]
                    m = (e + r) / 2
                    out = R + .7 + w / 2 * abs(math.cos(m)) + th / 2 * abs(math.sin(m))
                    t = Text(p[0] + out * math.cos(m), p[1] + out * math.sin(m), text, "angle", w, th)
                    lines = [ray, *zip(arc, arc[1:])]
                    if _clear(d, t.box, lines, ink, .25) and not any(_on_top(*ray, *i) for i in ink):
                        c = R * .1 + sum(_cross(*ray, *i) for i in ink)
                        if best is None or c < best[0]:
                            best = c, t, lines, (p, math.degrees(r), math.degrees(e), R, text)
        if best:
            done += 1
            d.texts.append(best[1])
            d.lines += [Line(*q, "angle") for q in best[2]]
            d.angles.append(best[3])
        else:
            d.left_out.append(f"sloping edge, {text} off: no free place for its angle" if done < limit else f"sloping edge, {text} off: more than {limit} angles")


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
    small = sorted((k for k in by if float(k) * s < RADIUS), key=float)
    if small:
        d.left_out.append(f"radius {', '.join(small[:8])}: too small to point at on 1:{d.scale}")
    if shown.leaning:
        d.left_out.append(f"radius {', '.join(map(str, shown.leaning[:6]))}: on a leaning face, not its true shape in this view")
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
            if b[2] > W + LEVEL_ZONE - .5 or not _clear(d, b, [(tip, end)], ()):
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
        d.radii.append((a["part"], a["centre"], a["r"], text, a["angles"], tip, end))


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


def _anchors(d, shown, parts, n=40, spread=False):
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
    if spread:
        return good[::max(1, len(good) // n)]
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
            outside.append([ids, pts, _sized(wrap(text), "label", style, wide)])
        else:
            d.left_out.append(f"label {text!r}: its part shows too thin here to point at")
    W, th = d.size[0], style["text_mm"]
    x_run = max([W + LEVEL_ZONE] + [t.box[2] + 1.5 for t in d.texts if t.kind == "level"])
    x_text, chosen = x_run + LEADER_RUN, []
    reach = [(e, max(e[0][0], e[1][0]), min(e[0][1], e[1][1]) - .3, max(e[0][1], e[1][1]) + .3) for e in ink]
    for ids, pts, t in outside:                               # a leader runs along no edge and through no text
        taken = [q.box for q in d.texts]

        def cost(p):
            run = (p, (x_run, p[1]))
            near = [e for e, x, lo, hi in reach if lo <= p[1] <= hi and x > p[0]]        # the run is horizontal
            never = (sum(_on_top(*run, *e) for e in near) + sum(_hits(b, *run) for b in taken)
                     + sum(_on_top(*run, i.a, i.b, 1.0) or _cross(*run, i.a, i.b) for i in d.lines)
                     + sum(math.dist(p, q) < ARROW + DOT + .3 or _hits((min(q[0], q[0] + ARROW * v[0]) - DOT, min(q[1], q[1] + ARROW * v[1]) - DOT,
                           max(q[0], q[0] + ARROW * v[0]) + DOT, max(q[1], q[1] + ARROW * v[1]) + DOT), *run) for q, v in d.arrows)
                     + sum(max(abs(p[0] - q[0]), abs(p[1] - q[1])) < TICK + DOT for q in d.ticks)
                     + sum(_overlap((p[0] - DOT, p[1] - DOT, p[0] + DOT, p[1] + DOT), b) for b in taken) )
            return never, sum(_cross(*run, *e) for e in near) * .6 + (W - p[0]) * .05        # crossing is only less nice
        p = min(pts, key=cost)
        if cost(p)[0] or sum(_cross(p, (x_run, p[1]), *e) for e in ink) > 4:          # a long way out: try right beside the part
            if _beside(d, shown, ids, t, ink, style, wide):
                continue
        if cost(p)[0]:
            d.left_out.append(f"label {' '.join(t.text.split())!r}: no free line for its leader")
            continue
        chosen.append((p, t, ids))
        d.dots.append(p)
        d.lines.append(Line(p, (x_run, p[1]), "leader"))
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
    for (p, t, ids), y in zip(chosen, ys):
        t.x, t.y = x_text + 1 + t.w / 2, y
        d.texts.append(t)
        d.lines.append(Line((x_run, p[1]), (x_text, y), "leader"))
        d.labels.append({"part": ids[0], "text": t.text, "at": (t.x, t.y), "dot": p, "mid": (x_run, p[1]), "end": (x_text, y)})


def _beside(d, shown, ids, t, ink, style, wide):
    """The label on free space close to its part, with a short leader."""
    pts, best = _anchors(d, shown, ids, 24, spread=True), None
    for L in (6, 9, 13):                                      # the shortest leader that works
        far, near = L + t.w + 2, {}
        for p in pts:
            near[p] = [e for e in ink if min(e[0][0], e[1][0]) < p[0] + far and max(e[0][0], e[1][0]) > p[0] - far
                       and min(e[0][1], e[1][1]) < p[1] + far and max(e[0][1], e[1][1]) > p[1] - far]
            spot = p[0] - DOT, p[1] - DOT, p[0] + DOT, p[1] + DOT
            if any(max(abs(p[0] - q[0]), abs(p[1] - q[1])) < TICK + DOT for q in d.ticks + d.dots) or any(_overlap(spot, q.box) for q in d.texts):
                continue
            for k in (0, 1, 2, 4, 5, 6, 7, 8, 10, 11):        # every 30 degrees, but not straight up or down
                x, y = math.cos(k * math.pi / 6), math.sin(k * math.pi / 6)
                end = p[0] + L * x, p[1] + L * y
                b = Text(end[0] + math.copysign(t.w / 2 + .8, x), end[1], t.text, "label", t.w, t.h)
                if b.box[0] < 1 or b.box[2] > d.size[0] - 1 or b.box[1] < 1 or b.box[3] > d.size[1] - 1:
                    continue
                c = sum(_cross(p, end, *e) for e in near[p])
                if c > 2 or (best and c >= best[0][0]):
                    continue
                if _clear(d, b.box, [(p, end)], near[p], .6) and not any(_on_top(p, end, *e) for e in near[p]):
                    best = (c, L), b, p, end
        if best:
            break
    if not best or best[0][0] > 2:
        return False
    d.texts.append(best[1])
    d.dots.append(best[2])
    d.lines.append(Line(best[2], best[3], "leader"))
    d.labels.append({"part": ids[0], "text": best[1].text, "at": (best[1].x, best[1].y), "dot": best[2], "end": best[3]})
    return True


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
                    d.labels.append({"part": part, "text": t.text, "at": (t.x, t.y)})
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
        if any(_overlap(t.box, (x - TICK, y - TICK, x + TICK, y + TICK), .05) for x, y in d.ticks):
            bad(f"slash on {t.text!r}", t)
        if any(_overlap(t.box, (x - DOT, y - DOT, x + DOT, y + DOT)) for x, y in d.dots):
            bad(f"label dot on {t.text!r}", t)
    marks = [((x, y), (x, y), DOT, "label dot") for x, y in d.dots] + [(p, (p[0] + ARROW * v[0], p[1] + ARROW * v[1]), .4, "arrow") for p, v in d.arrows]
    marks += [((x, y), (x, y), TICK * .7, "slash") for x, y in d.ticks]
    for i, (a, b, r, n) in enumerate(marks):
        for c, e, q, m in marks[i + 1:]:
            if n == m == "slash":
                continue
            if min(math.dist(x, y) for x in (a, b, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)) for y in (c, e, ((c[0] + e[0]) / 2, (c[1] + e[1]) / 2))) < r + q:
                bad(f"{n} on {m}")
    for i, p in enumerate(d.lines):
        for q in d.lines[i + 1:]:
            if _on_top(p.a, p.b, q.a, q.b, .2):
                bad(f"{p.kind} line on {q.kind} line", p, q)
            elif {"leader", "radius", "angle"} & {p.kind, q.kind} and _cross(p.a, p.b, q.a, q.b):
                bad(f"{p.kind} line crosses {q.kind} line", p, q)
        if p.kind in ("leader", "radius") and any(_on_top(p.a, p.b, *e, .15) for e in ink):
            bad(f"{p.kind} line runs along a part edge", p)


def arrange(shown, scale, labels, style, wide, already=None) -> Drawing:
    """wide(text) gives the printed width in mm. `already` collects the chains of earlier views, to avoid repeats."""
    d = Drawing(scale, ((shown.u1 - shown.u0) / scale, (shown.v1 - shown.v0) / scale))
    ink = _ink(d, shown)
    already = set() if already is None else already
    _chains(d, shown, style, wide, already)
    if shown.view.kind != "plan":
        _levels(d, shown, style, wide)
    _stacks(d, shown, style, wide, ink, already)
    d.axes = [e for q in shown.tubes for e in _tube_axis(d, shown, q)]
    _angles(d, shown, style, wide, ink)
    _radii(d, shown, style, wide, ink)
    _labels(d, shown, sorted(labels, key=lambda q: not q.get("inside")), style, wide, ink)
    check(d, ink)
    return d


def _tube_axis(d, shown, tube):
    """Its centre line, only where the tube can be seen."""
    i, k, lo, hi, f, t = tube
    c, n, runs = (lo + hi) / 2, max(int((t - f) / shown.cell), 1), []
    for j in range(n):
        at = f + (j + .5) * (t - f) / n
        p = (c, at) if k == 0 else (at, c)
        x, y = int((p[0] - shown.u0) / shown.cell), int((p[1] - shown.v0) / shown.cell)
        if 0 <= x < shown.nu and 0 <= y < shown.nv and shown.owner[y * shown.nu + x] == i:
            if runs and runs[-1][2] == j - 1:
                runs[-1][1:] = p, j
            else:
                runs.append([p, p, j])
    return [tuple(((p[0] - shown.u0) / d.scale, (p[1] - shown.v0) / d.scale) for p in r[:2]) for r in runs if math.dist(*r[:2]) > 5 * shown.cell]


def detail_scale(box, main, choices=(1, 2, 5, 10, 20)):
    """Largest scale at which the detail stays under 120 mm, but always larger than its view."""
    return next((s for s in choices if max(box[2] - box[0], box[3] - box[1]) / s <= 120 and s < main), max([s for s in choices if s < main], default=1))


def best_scale(size, choices=(1, 2, 5, 10, 20, 25, 50, 100, 200)) -> int:
    """Largest scale at which one view with its dimensions fits on half an A3 sheet."""
    return next((s for s in choices if max(size[0], size[1]) / s <= 140 and size[2] / s <= 205), choices[-1])
