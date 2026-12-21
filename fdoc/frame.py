"""Step 2, views: the object's own directions, and what each elevation or section shows. Numbers only, in mm.

Object coordinates: x to the right seen from the front, y from front to back, z up (z stays the project height).
View coordinates:   u right, v up, w away from the viewer.
"""
from __future__ import annotations

import math
from bisect import bisect_left
from collections import defaultdict

INF = float("inf")
SIDES = {"Front": (0, 1), "Back": (0, -1), "Left": (1, 0), "Right": (-1, 0)}     # looking direction


# ---- object frame -----------------------------------------------------------------------------------------------
def _hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def half(seq):
        h = []
        for p in seq:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(pts[::-1])


def own_angle(parts) -> float:
    """Rotation of the smallest rectangle around the footprint, so a turned cabinet still gets a true front."""
    h = _hull([(round(x, 2), round(y, 2)) for p in parts for f in p["faces"] for lp in f for x, y, _ in lp])
    best = (INF, 0.0)
    for (x0, y0), (x1, y1) in zip(h, h[1:] + h[:1]):
        a = math.atan2(y1 - y0, x1 - x0) % (math.pi / 2)
        a = 0.0 if min(a, math.pi / 2 - a) < 1e-3 else a
        c, s = math.cos(a), math.sin(a)
        us, vs = [x * c + y * s for x, y in h], [-x * s + y * c for x, y in h]
        best = min(best, (round((max(us) - min(us)) * (max(vs) - min(vs)), 0), a))
    return best[1]


class Model:
    """The parts in object coordinates, with the origin at the front left corner."""

    def __init__(self, parts, turn: int | None = None, around=()):
        self.source, self.around_source, base = parts, around or (), own_angle(parts)
        if turn is None:
            self._turn(base)
            turn = self._guess_front()
        self.turn = turn % 4
        self._turn(base + self.turn * math.pi / 2)

    def _turn(self, a):
        c, s = math.cos(a), math.sin(a)
        raw = [[[[(x * c + y * s, -x * s + y * c, z) for x, y, z in lp] for lp in f] for f in p["faces"]] for p in self.source]
        x0 = min(q[0] for p in raw for f in p for lp in f for q in lp)
        y0 = min(q[1] for p in raw for f in p for lp in f for q in lp)
        self.angle, self.origin = a, (x0, y0)
        self.parts = []
        for p, faces in zip(self.source, raw):
            faces = [[[(x - x0, y - y0, z) for x, y, z in lp] for lp in f] for f in faces]
            ax = list(zip(*(q for f in faces for lp in f for q in lp)))
            self.parts.append({**{k: p[k] for k in ("guid", "id", "type", "material")}, "floor": p.get("floor"), "layer": p.get("layer"), "faces": faces,
                               "box": [(min(a), max(a)) for a in ax]})
        self.main = [self._main_edges(k) for k in range(3)]
        self.around = [{"faces": [[[(*self.local(q), q[2]) for q in lp] for lp in f] for f in p["faces"]]}
                       for p in self.around_source]           # what stands nearby: background only, never measured
        self.size = tuple(max(p["box"][i][1] for p in self.parts) - min(p["box"][i][0] for p in self.parts) for i in range(3))

    def _main_edges(self, k, tol=.75):
        """Edges less than a millimetre apart count as one, with the same value in every view: that of the largest flat
        face there, else the exact top or side of an arc (the mesh stands slightly outside it), else the longest edge."""
        w, flat, arc = defaultdict(float), defaultdict(float), defaultdict(float)
        for p in self.parts:
            for f in p["faces"]:
                n = _normal(f[0])
                if n and abs(n[k]) > .9999:
                    flat[round(f[0][0][k], 2)] += math.prod(max(q[i] for q in f[0]) - min(q[i] for q in f[0]) for i in range(3) if i != k)
                n = n if len(f[0]) > 5 else None
                j = next((j for j in range(3) if n and j != k and abs(n[j]) > .9999), None)
                for c, r, start, sweep in arcs_in([(q[k], q[3 - j - k]) for q in f[0]]) if j is not None else ():
                    for s, to in ((1, 0.0), (-1, math.pi)):
                        if any(abs((start + sweep * i / 16 - to + math.pi) % (2 * math.pi) - math.pi) < .12 for i in range(17)):
                            arc[round(c[0] + s * r, 2)] += r
                for lp in f:
                    for a, b in zip(lp, lp[1:] + lp[:1]):
                        if abs(a[k] - b[k]) < .02:
                            w[round(a[k], 2)] += math.dist(a, b)
        self.firm = getattr(self, "firm", {})
        self.firm[k] = sorted({*flat, *arc})
        out = []
        for x in sorted({*w, *flat, *arc}, key=lambda x: (-flat[x], -arc[x], -w[x])):
            i = bisect_left(out, x)
            if all(abs(x - y) > tol for y in out[max(0, i - 1):i + 1]):
                out.insert(i, x)
        return out

    def main_edge(self, k, x, tol=.75, end=0):
        """end -1 or 1: x is the low or high end of something, so the outermost surface there counts."""
        if end:
            f = self.firm[k][bisect_left(self.firm[k], x - tol):bisect_left(self.firm[k], x + tol)]
            if f:
                return f[0] if end < 0 else f[-1]
        e = self.main[k]
        i = bisect_left(e, x)
        near = min(e[max(0, i - 1):i + 1], key=lambda y: abs(y - x), default=x)
        return near if abs(near - x) <= tol else x

    def world(self, p):
        """Object coordinates on plan -> project coordinates, in mm."""
        c, s, x, y = math.cos(self.angle), math.sin(self.angle), p[0] + self.origin[0], p[1] + self.origin[1]
        return x * c - y * s, x * s + y * c

    def local(self, p):
        c, s = math.cos(self.angle), math.sin(self.angle)
        return p[0] * c + p[1] * s - self.origin[0], -p[0] * s + p[1] * c - self.origin[1]

    def _guess_front(self) -> int:
        """The face that shows the most different parts; on a clearly long object only the two long faces count."""
        w, d, _ = self.size
        names = ["Front", "Right", "Back", "Left"]                     # the side that each quarter turn brings to the front
        score = []
        for k, n in enumerate(names):
            if (w > 1.15 * d and k % 2) or (d > 1.15 * w and not k % 2):
                continue
            g = Shown(self, View(n, "elevation", SIDES[n]), cells=90)
            score.append((sum(1 for c in g.seen.values() if len(c) > 8), -k))
        return -max(score)[1]

    def plan_cut(self):
        """Height for the plan: through the body, where what is cut reaches across the whole footprint. None = look from
        above, for a table or anything else with only legs under a top."""
        lo, hi = min(p["box"][2][0] for p in self.parts), max(p["box"][2][1] for p in self.parts)
        best = None
        for i in range(4, 57):
            at = lo + (hi - lo) * i / 60 + .013
            hit = [p["box"] for p in self.parts if p["box"][2][0] < at < p["box"][2][1] and p["box"][2][1] - p["box"][2][0] >= 60]
            if hit and all(max(b[k][1] for b in hit) - min(b[k][0] for b in hit) > .9 * self.size[k] for k in (0, 1)):
                near = sum(1 for p in self.parts for e in p["box"][2] if abs(e - at) < 3)
                score = len(hit) - near - abs(i / 60 - .5) * 2
                if best is None or score > best[0]:
                    best = score, at
        return best and best[1]

    def story_plans(self, stories, cut=1100.0, below=0.0):
        """One plan for every story the object reaches into: [(name, story index, cut height or None, floor)], heights in mm.
        Cut and floor follow Archicad's own floor plan cut plane: `cut` above the story level, down to `below` under it."""
        lo, hi = min(p["box"][2][0] for p in self.parts), max(p["box"][2][1] for p in self.parts)
        s = sorted(stories, key=lambda q: q["level"])
        out = []
        for k, q in enumerate(s):
            top = s[k + 1]["level"] if k + 1 < len(s) else math.inf
            if hi > q["level"] + 1 and lo < top - 1:
                floor = q["level"] - below if k else min(lo, q["level"] - below) - 1
                h = q["level"] + cut
                out.append((q["name"] or f"Story {q['index']}", q["index"], h if h < hi else None, floor))
        return out

    def on_story(self, index, cut):
        """Like Archicad's plan of a story: the elements placed on it, and those of other stories that the cut goes through.
        None when the parts do not say their story (a saved sample): then the plan is clipped at the story's floor."""
        if any(p.get("floor") is None for p in self.parts):
            return None
        return frozenset(i for i, p in enumerate(self.parts) if p["floor"] == index
                         or (cut is not None and p["box"][2][0] < cut < p["box"][2][1]))

    def suggest_cut(self, axis: int, lo=None, hi=None) -> float:
        """Crosses the most parts, but never runs inside a board that lies parallel to the cut. lo, hi: only in this stretch."""
        if lo is None:
            lo, hi = min(p["box"][axis][0] for p in self.parts), max(p["box"][axis][1] for p in self.parts)
        size = hi - lo
        best = (-INF, lo + size / 2)
        for i in range(4, 57):
            at = lo + size * i / 60 + 0.013
            hit = [p["box"][axis] for p in self.parts if p["box"][axis][0] < at < p["box"][axis][1]]
            flat = sum(1 for a, b in hit if b - a < 45)
            near = sum(1 for p in self.parts for e in p["box"][axis] if abs(e - at) < 3)
            best = max(best, (len(hit) - 4 * flat - near - abs(i / 60 - .5) * 2, at))
        return best[1]


class View:
    """kind: plan, elevation or section. A section keeps its cut position, in mm along the looking direction."""

    def __init__(self, name, kind, look=(0, 1), cut=None, on=True):
        self.name, self.kind, self.look, self.cut, self.on = name, kind, look, cut, on

    @classmethod
    def at_angle(cls, name, degrees):
        """0 looks at the front, 90 at the left side, and so on round the object."""
        a = math.radians(degrees)
        v = cls(name, "elevation", (math.sin(a), math.cos(a)))
        v.degrees = degrees
        return v

    @classmethod
    def by_line(cls, name, kind, a, b, side=1):
        """A view the way Archicad places one: a line on the plan, and the side of it that is looked at.
        side 1 looks to the left of the direction a-b, side -1 to the right."""
        v = cls(name, kind)
        v.set_line(a, b, side)
        return v

    line = box = scale = parent = None                        # box and scale: an enlarged detail of the view `parent`
    floor = story = None                                      # a story plan shows nothing below `floor` (mm), like Archicad's
    only = None                                               # part indices a story plan shows: those of its story

    def follow(self):
        """A detail shows what its view shows, also after that view was moved or turned round."""
        p = self.parent
        if self.look[0] * p.look[0] + self.look[1] * p.look[1] < -.99 and self.kind != "plan":
            u0, v0, u1, v1 = self.box
            self.box = (-u1, v0, -u0, v1)
        self.look, self.cut = p.look, p.cut

    def set_line(self, a, b, side=None):
        self.line, self.side = [tuple(a), tuple(b)], side or self.side
        L = math.dist(a, b) or 1.0
        dx, dy = (round((q - p) / L, 9) for p, q in zip(a, b))
        self.look = (-dy * self.side + 0.0, dx * self.side + 0.0)
        if self.kind == "section":                            # a hair off, so it never lies exactly in a face
            self.cut = a[0] * self.look[0] + a[1] * self.look[1] + .013

    def to_uvw(self, p):
        if self.kind == "plan":
            return p[0], p[1], -p[2]
        dx, dy = self.look
        return p[0] * dy - p[1] * dx, p[2], p[0] * dx + p[1] * dy

    @property
    def crop(self):
        """A drawn line shows only what lies along it, like a section line in Archicad: (from, to) in u."""
        return tuple(sorted(round(self.to_uvw((*p, 0))[0], 2) for p in self.line)) if self.line else None

    @property
    def key(self):
        return self.kind, self.look, self.cut, self.crop, self.box, self.floor, self.only


# ---- helpers ----------------------------------------------------------------------------------------------------
def _normal(lp):
    n = [0.0, 0.0, 0.0]
    for (x0, y0, z0), (x1, y1, z1) in zip(lp, lp[1:] + lp[:1]):
        n[0] += (y0 - y1) * (z0 + z1)
        n[1] += (z0 - z1) * (x0 + x1)
        n[2] += (x0 - x1) * (y0 + y1)
    k = math.hypot(*n)
    return (n[0] / k, n[1] / k, n[2] / k) if k > 1e-9 else None


def _true_radii(face, n):
    """Radii of a leaning face, measured in its own plane."""
    if max(len(lp) for lp in face) < 6:
        return []
    h = (1, 0, 0) if abs(n[0]) < .8 else (0, 1, 0)
    d = sum(a * b for a, b in zip(h, n))
    u = [a - d * b for a, b in zip(h, n)]
    L = math.hypot(*u)
    u = [a / L for a in u]
    w = (n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0])
    return [r for lp in face for _, r, _, _ in arcs_in([(sum(a * b for a, b in zip(q, u)), sum(a * b for a, b in zip(q, w))) for q in lp])]


def bridge(loops):
    """Outline with its holes joined in by a zero-width slit, for a canvas that has no holes."""
    out = list(loops[0])
    for h in loops[1:]:
        i, j = min(((i, j) for i in range(len(out)) for j in range(len(h))),
                   key=lambda t: (out[t[0]][0] - h[t[1]][0]) ** 2 + (out[t[0]][1] - h[t[1]][1]) ** 2)
        out[i + 1:i + 1] = h[j:] + h[:j + 1] + [out[i]]
    return out


def _clip(lp, k, at, sign=1):
    """The part of a loop where coordinate k is above `at` (below it with sign -1)."""
    out = []
    for a, b in zip(lp, lp[1:] + lp[:1]):
        ia, ib = (a[k] - at) * sign >= 0, (b[k] - at) * sign >= 0
        if ia:
            out.append(a)
        if ia != ib:
            t = (at - a[k]) / (b[k] - a[k])
            q = [x + t * (y - x) for x, y in zip(a, b)]
            q[k] = at
            out.append(tuple(q))
    return out


def arcs_in(lp):
    """Rounded parts of a flat outline: [(centre, radius, start angle, sweep)].
    Archicad turns an arc into equal pieces that touch the true circle at their middles (checked against the exact arcs of
    walls, slabs and shells), so the distance from the centre to the middle of a piece is the exact radius."""
    lp = [p[:2] for i, p in enumerate(lp) if math.dist(p[:2], lp[i - 1][:2]) > 1e-3]
    n = len(lp)
    if n < 4:
        return []
    ch = [(lp[(i + 1) % n][0] - lp[i][0], lp[(i + 1) % n][1] - lp[i][1]) for i in range(n)]
    L = [math.hypot(*c) for c in ch]
    turn = [math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]) for a, b in zip(ch, ch[1:] + ch[:1])]

    def goes_on(i):                                           # chord i and the next one belong to one circle
        j = (i + 1) % n
        return abs(L[i] - L[j]) < .02 * L[i] + .02 and .015 < abs(turn[i]) < .62
    start = next((i for i in range(n) if not goes_on(i - 1)), 0)
    out, i = [], 0
    while i < n:
        k = i
        while k + 1 < n and goes_on((start + k) % n) and (k == i or abs(turn[(start + k) % n] - turn[(start + k - 1) % n]) < .02):
            k += 1
        if k - i >= 2:                                        # three chords or more
            t = sum(turn[(start + m) % n] for m in range(i, k)) / (k - i)
            c = sum(L[(start + m) % n] for m in range(i, k + 1)) / (k - i + 1)
            r = c / 2 / math.tan(abs(t) / 2)
            p, q = lp[(start + i) % n], lp[(start + i + 1) % n]
            h, s = r, math.copysign(1, t)
            d = math.dist(p, q)
            m = ((p[0] + q[0]) / 2 - (q[1] - p[1]) / d * h * s, (p[1] + q[1]) / 2 + (q[0] - p[0]) / d * h * s)
            out.append((m, r, math.atan2(p[1] - m[1], p[0] - m[0]), t * (k - i + 1)))
        i = k + 1
    return out


def _cut_loops(faces, w0):
    """Outline of a solid where the plane w = w0 goes through it."""
    segs = []
    for f in faces:
        x = []
        for lp in f:
            for a, b in zip(lp, lp[1:] + lp[:1]):
                if (a[2] < w0) != (b[2] < w0):
                    t = (w0 - a[2]) / (b[2] - a[2])
                    x.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        x.sort()
        segs += [(a, b) for a, b in zip(x[::2], x[1::2]) if math.dist(a, b) > 1e-3]
    return _chain(segs)


def _outline(loops):
    """Flat faces side by side -> their common outline. The top of a curved wall comes as many small quads."""
    once = {}
    for lp in loops:
        for a, b in zip(lp, lp[1:] + lp[:1]):
            k = tuple(sorted((tuple(round(x, 1) for x in a[:2]), tuple(round(x, 1) for x in b[:2]))))
            if k in once:
                del once[k]
            elif k[0] != k[1]:
                once[k] = (a[:2], b[:2])
    return _chain(list(once.values()))


def _chain(segs):
    """Loose segments -> closed loops."""
    ends = defaultdict(list)
    key = lambda p: (round(p[0], 1), round(p[1], 1))                                                   # noqa: E731
    for i, (a, b) in enumerate(segs):
        ends[key(a)].append((i, b))
        ends[key(b)].append((i, a))
    used, loops = set(), []
    for i, (a, b) in enumerate(segs):
        if i in used:
            continue
        used.add(i)
        lp = [a, b]
        while True:
            nxt = next(((k, q) for k, q in ends[key(lp[-1])] if k not in used), None)
            if not nxt:
                break
            used.add(nxt[0])
            lp.append(nxt[1])
        if len(lp) > 3 and key(lp[0]) == key(lp[-1]):
            loops.append(lp[:-1])
    return loops


def _inside(p, lp):
    r = False
    for (x0, y0), (x1, y1) in zip(lp, lp[1:] + lp[:1]):
        if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0):
            r = not r
    return r


def merge(segs, tol=0.35):
    """Lines drawn on top of each other become one line. Returns (lines, how many were doubled)."""
    groups, other, n = {0: [], 1: []}, {}, 0
    for a, b in segs:
        if abs(a[1] - b[1]) < tol:
            groups[0].append(((a[1] + b[1]) / 2, min(a[0], b[0]), max(a[0], b[0])))
        elif abs(a[0] - b[0]) < tol:
            groups[1].append(((a[0] + b[0]) / 2, min(a[1], b[1]), max(a[1], b[1])))
        else:
            other[tuple(sorted(((round(a[0]), round(a[1])), (round(b[0]), round(b[1])))))] = (a, b)
    out = []
    for flip, g in groups.items():
        g.sort()
        rows = []
        for at, lo, hi in g:
            if rows and at - rows[-1][0] < tol:
                rows[-1][1].append((lo, hi))
            else:
                rows.append((at, [(lo, hi)]))
        for at, iv in rows:
            iv.sort()
            run = list(iv[0])
            done = []
            for lo, hi in iv[1:]:
                if lo <= run[1] + 0.5:
                    n += lo < run[1] - 2
                    run[1] = max(run[1], hi)
                else:
                    done.append(run)
                    run = [lo, hi]
            out += [((at, lo), (at, hi)) if flip else ((lo, at), (hi, at)) for lo, hi in done + [run]]
    return out + list(other.values()), n


# ---- what a view shows ------------------------------------------------------------------------------------------
class Shown:
    """fills (far to near), lines, cut lines and the visible area of every part."""

    def __init__(self, model: Model, view: View, cells: int = 360, behind: "Shown | None" = None, margin: float = 400):
        """behind = the view of the object itself: then this is its surroundings, from the same cut or from its front on."""
        self.view, w0, parts, crop = view, view.cut, model.parts, view.crop or (-INF, INF)
        self.window = view.box or (crop[0], -INF, crop[1], INF)
        self.model = model
        if behind:
            b, parts = behind, model.around
            w0 = b.near - 1 if w0 is None else w0
            self.window = (max(crop[0], b.u0 - margin), b.v0 - margin, min(crop[1], b.u1 + margin), b.v1 + margin)
        self.cut_parts, self.cut_box = set(), {}
        faces = []                                           # (part, loops in uvw)
        for i, p in enumerate(parts):
            if view.only is not None and not behind and i not in view.only:
                continue
            faces += [(i, [[view.to_uvw(q) for q in lp] for lp in f]) for f in p["faces"]]
        if w0 is not None:
            by = defaultdict(list)
            for i, f in faces:
                by[i].append(f)
            caps = {i: self._in_window(_cut_loops(f, w0)) for i, f in by.items()}
            faces = [(i, [c for c in (_clip(lp, 2, w0) for lp in f) if len(c) > 2]) for i, f in faces]
        else:
            caps = {}
        if view.kind == "plan" and view.floor is not None and view.only is None:   # the story below is not part of this plan
            faces = [(i, [c for c in (_clip(lp, 2, -view.floor, -1) for lp in f) if len(c) > 2]) for i, f in faces]
            faces = [(i, f) for i, f in faces if f]
        self.tubes = [] if behind else self._tubes(parts, faces)
        self.open = [(False, False), (False, False)]          # per direction: cropped at the low end, at the high end
        for k in (0, 1):
            x = [q[k] for _, f in faces for lp in f for q in lp]
            if x:
                self.open[k] = min(x) < self.window[k] - .5, max(x) > self.window[k + 2] + .5
        faces = [(i, f) for i, f in ((i, self._in_window(f)) for i, f in faces) if f]
        pts = [q for _, f in faces for lp in f for q in lp]
        if not pts:
            raise ValueError("this view shows nothing: the cut is outside the object")
        self.u0, self.u1 = min(q[0] for q in pts), max(q[0] for q in pts)
        self.v0, self.v1 = min(q[1] for q in pts), max(q[1] for q in pts)
        self.near = min(q[2] for q in pts)
        self.cell = max(self.u1 - self.u0, self.v1 - self.v0, 1.0) / cells
        self.nu, self.nv = (int((b - a) / self.cell) + 2 for a, b in ((self.u0, self.u1), (self.v0, self.v1)))
        self.depth, self.owner = [INF] * (self.nu * self.nv), [-1] * (self.nu * self.nv)
        fills, normals = [], {}
        for k, (i, f) in enumerate(faces):
            n = _normal(f[0])
            normals[k] = n
            if n and abs(n[2]) > 0.02:
                a, b = -n[0] / n[2], -n[1] / n[2]
                self._fill(f, a, b, f[0][0][2] - a * f[0][0][0] - b * f[0][0][1], i)
                fills.append((sum(q[2] for q in f[0]) / len(f[0]), i, [[q[:2] for q in lp] for lp in f], False))
        fills.sort(key=lambda t: -t[0])
        cut = []
        for i, loops in caps.items():
            if loops:
                self.cut_parts.add(i)
                self._fill(loops, 0, 0, w0 - 0.5, i)
                cut += [(a, b) for lp in loops for a, b in zip(lp, lp[1:] + lp[:1]) if not self._on_crop(a, b)]
                outer = [lp for lp in loops if sum(_inside(lp[0], o) for o in loops if o is not lp) % 2 == 0]
                for o in outer:
                    fills.append((w0, i, [o] + [h for h in loops if h not in outer and _inside(h[0], o)], True))
                q = [q for lp in loops for q in lp]
                self.cut_box[i] = (min(x for x, _ in q), min(y for _, y in q), max(x for x, _ in q), max(y for _, y in q))
        self.fills = [(i, bridge(lp), c) for _, i, lp, c in fills]
        self.cut_lines, self.doubled = merge(cut)
        lines, n = merge(self._edges(faces, normals, w0))
        self.lines, self.doubled = self._no_crumbs(lines), self.doubled + n
        self.seen = defaultdict(list)                        # part -> visible cells
        for c, i in enumerate(self.owner):
            if i >= 0:
                self.seen[i].append(c)
        self.arcs, self.leaning = [], []
        if not behind:
            self.arcs = self._arcs(faces, normals, caps)
            self.leaning = sorted({round(r) for k, (i, f) in enumerate(faces) if normals[k] and .25 < abs(normals[k][2]) < .9995
                                   and len(self.seen.get(i, ())) > 12 for r in _true_radii(f, normals[k])})

    def exact(self, axis, x, end=0):
        """The main edge at x, so one edge has one value in every view."""
        dx, dy = self.view.look
        if self.view.kind == "plan":
            return self.model.main_edge(axis, x, end=end)
        if axis:
            return self.model.main_edge(2, x, end=end)
        if abs(dx) < 1e-6:
            return dy * self.model.main_edge(0, x * dy, end=end * dy)
        if abs(dy) < 1e-6:
            return -dx * self.model.main_edge(1, -x * dx, end=-end * dx)
        return x                                              # looked at from an angle: no edge list for that direction

    def _tubes(self, parts, faces):
        """Slim round parts seen from the side, dimensioned to their centre: [(part, axis across, low, high, from, to)]."""
        out = []
        for i in sorted({i for i, f in faces if f}):          # what the cut left over
            q = [self.view.to_uvw(q) for f in parts[i]["faces"] for lp in f for q in lp]
            b = [(min(c), max(c)) for c in zip(*q)]
            d = [hi - lo for lo, hi in b]
            for k in (0, 1):
                if 0 < d[k] <= 80 and abs(d[k] - d[2]) < 1 and d[1 - k] > 5 * d[k]:
                    c, w = sum(b[k]) / 2, sum(b[2]) / 2
                    if max(math.hypot(p[k] - c, p[2] - w) for p in q) < .56 * d[k]:       # a square bar reaches .71
                        out.append((i, k, *b[k], *b[1 - k]))
        return out

    def _no_crumbs(self, lines):
        """Leftovers of the hidden-line grid: short bits that end nowhere, or lie on a longer line. Real small edges, such as
        the pieces of a curve, join another edge exactly at their ends."""
        near, short = .7 * self.cell, 5 * self.cell
        lines = [e for e in lines if math.dist(*e) > .05]

        def beside(p, e):
            (x0, y0), (x1, y1) = e
            if not (min(x0, x1) - near <= p[0] <= max(x0, x1) + near and min(y0, y1) - near <= p[1] <= max(y0, y1) + near):
                return False
            return abs((x1 - x0) * (p[1] - y0) - (y1 - y0) * (p[0] - x0)) / (math.dist(*e) or 1) <= near
        while True:
            every, ends = lines + self.cut_lines, defaultdict(int)
            for e in every:
                for p in e:
                    ends[round(p[0]), round(p[1])] += 1
            drop = set()
            for e in lines:
                if math.dist(*e) >= short:
                    continue
                joined = [sum(ends.get((round(p[0]) + a, round(p[1]) + b), 0) for a in (-1, 0, 1) for b in (-1, 0, 1)) > 1 + (math.dist(*e) < 2)
                          for p in e]
                if all(joined):
                    continue
                touch = [[o for o in every if o is not e and beside(p, o)] for p in e]
                if not all(touch) or (not any(joined) and any(o in touch[1] and math.dist(*o) > 3 * math.dist(*e) for o in touch[0])):
                    drop.add(id(e))
                elif all(math.dist(*o) < short for t in touch for o in t) and len({id(o) for t in touch for o in t}) < 3:
                    drop.add(id(e))                           # two or three bits that only touch each other
            if not drop:
                break
            lines = [e for e in lines if id(e) not in drop]
        small = [e for e in lines if math.dist(*e) < short]   # groups of bits, thinner than a grid cell together
        big = [e for e in lines + self.cut_lines if math.dist(*e) >= short]
        groups = []
        for e in small:
            mine = [g for g in groups if any(beside(p, o) for p in e for o in g) or any(beside(p, e) for o in g for p in o)]
            groups = [g for g in groups if all(g is not m for m in mine)] + [[e] + [o for g in mine for o in g]]
        drop = set()
        for g in groups:
            pts = [p for e in g for p in e]
            w, h = sorted(max(p[k] for p in pts) - min(p[k] for p in pts) for k in (0, 1))
            if w < self.cell and h < short and not any(math.dist(p, q) < .3 for p in pts for e in big for q in e):
                if not any(beside(p, e) for p in pts for e in big) or any(all(beside(p, e) for p in pts) for e in big):
                    drop |= {id(e) for e in g}
        return [e for e in lines if id(e) not in drop]

    def _in_window(self, loops):
        for k, at, sign in ((0, self.window[0], 1), (0, self.window[2], -1), (1, self.window[1], 1), (1, self.window[3], -1)):
            if abs(at) < INF:
                loops = [c for c in (_clip(lp, k, at, sign) for lp in loops) if len(c) > 2]
        return loops

    def _on_crop(self, a, b):
        """An edge that only exists because the view stops there is not drawn."""
        return any(abs(a[k % 2] - at) < .01 and abs(b[k % 2] - at) < .01 for k, at in enumerate(self.window))

    def _arcs(self, faces, normals, caps):
        """Visible arcs that show their true shape: {centre, r, angles (where it is visible), part}. Stacked equal ones count once."""
        level = defaultdict(list)
        for k, (i, f) in enumerate(faces):
            if normals[k] and abs(normals[k][2]) > .9995:
                level[i, round(f[0][0][2], 1)] += f
        flat = [(i, lp, w) for (i, w), loops in level.items() for lp in (_outline(loops) if len(loops) > 1 else loops)]
        flat += [(i, lp, self.view.cut - .5) for i, loops in caps.items() for lp in loops]
        out, eps, o = {}, max(1.5, 1.2 * self.cell), .8 * self.cell
        for i, lp, w in flat:
            for c, r, a0, sweep in arcs_in(lp):
                see = []
                for k in range(1, 10):
                    a = a0 + sweep * k / 10
                    x, y = math.cos(a), math.sin(a)
                    if max(self.at(c[0] + (r + q) * x, c[1] + (r + q) * y) for q in (o, -o)) >= w - eps:
                        see.append(a)
                key = (round(c[0] / 2), round(c[1] / 2), round(r))
                if len(see) >= 5 and len(see) > len(out.get(key, {"angles": ()})["angles"]):
                    out[key] = {"centre": c, "r": r, "angles": see, "part": i}
        return list(out.values())

    def _fill(self, loops, a, b, c, part):
        vs = [q[1] for lp in loops for q in lp]
        for r in range(max(0, int((min(vs) - self.v0) / self.cell)), min(self.nv, int((max(vs) - self.v0) / self.cell) + 1)):
            v = self.v0 + (r + .5) * self.cell
            x = sorted(p[0] + (v - p[1]) * (q[0] - p[0]) / (q[1] - p[1])
                       for lp in loops for p, q in zip(lp, lp[1:] + lp[:1]) if (p[1] > v) != (q[1] > v))
            for lo, hi in zip(x[::2], x[1::2]):
                i0, i1 = math.ceil((lo - self.u0) / self.cell - .5), math.floor((hi - self.u0) / self.cell - .5)
                for i in range(max(0, i0), min(self.nu - 1, i1) + 1):
                    w, k = a * (self.u0 + (i + .5) * self.cell) + b * v + c, r * self.nu + i
                    if w < self.depth[k] - 1e-6:
                        self.depth[k], self.owner[k] = w, part

    def at(self, u, v):
        i, r = int((u - self.u0) / self.cell), int((v - self.v0) / self.cell)
        return self.depth[r * self.nu + i] if 0 <= i < self.nu and 0 <= r < self.nv and u >= self.u0 and v >= self.v0 else INF

    def _edges(self, faces, normals, w0):
        """Edges a draughtsman would draw: real corners and outlines, not the facets of a curve; hidden ones removed."""
        own = defaultdict(list)
        for k, (i, f) in enumerate(faces):
            for lp in f:
                for a, b in zip(lp, lp[1:] + lp[:1]):
                    if w0 is not None and a[2] < w0 + .01 and b[2] < w0 + .01:
                        continue                              # lies in the cut: drawn by the cut line
                    if self._on_crop(a, b):
                        continue
                    key = tuple(sorted((tuple(round(x, 1) for x in a), tuple(round(x, 1) for x in b))))
                    own[(i, key)].append((k, a, b))
        out, eps = [], max(1.5, 1.2 * self.cell)
        for hits in own.values():
            _, a, b = hits[0]
            ns = [normals[k] for k, _, _ in hits if normals[k]]
            if len(ns) == 2:
                dot = abs(sum(x * y for x, y in zip(*ns)))
                if dot > 0.999 or (dot > 0.88 and ns[0][2] * ns[1][2] > 0):
                    continue
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 0.5:
                continue
            n = max(2, int(L / self.cell))
            px, py = -(b[1] - a[1]) / L * self.cell * .8, (b[0] - a[0]) / L * self.cell * .8
            run = None
            for s in range(n + 1):
                t = min(max((s + .0) / n, .5 / n), 1 - .5 / n)
                u, v, w = (a[j] + t * (b[j] - a[j]) for j in range(3))
                if max(self.at(u + px, v + py), self.at(u - px, v - py)) >= w - eps:
                    run = [s, s] if run is None else [run[0], s]
                if run and (run[1] != s or s == n):
                    run = [0 if run[0] <= 1 else run[0], n if run[1] >= n - 1 else run[1]]     # one sample short = the real end
                    if run[1] - run[0] > 1 or n <= 3:
                        out.append(tuple((a[0] + k / n * (b[0] - a[0]), a[1] + k / n * (b[1] - a[1])) for k in run))
                    run = None
        return out
