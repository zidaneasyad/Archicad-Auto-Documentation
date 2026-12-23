"""The "Arrange layouts" window: thumbnails of the pages, the chosen page at true size on its master, a tray for drawings that
are not on any sheet. The arrangement itself lives in fdoc/pages.py (pure); this file only shows it and turns mouse moves into
those operations. Nothing is made in Archicad here: "Create" hands the finished pages back.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import pages as pg
from . import raster, sheets

PER = ("Auto", "1", "2", "3", "4", "6")


class Editor:
    def __init__(self, app, items, master, area, arr, notes, others, on_create, art=None, name="Layout #", verb="Create"):
        """items: {name: view dict}; arr: the arrangement to start from; art(canvas, name, pt, z, tag) draws the real linework of a view
        (pt maps mm from the window's lower left corner to canvas pixels, z = pixels per mm, items get `tag`); False when it has none.
        name: how layouts are called until a rule is typed; verb: what the main button does with the layouts."""
        self.app, self.C, self.f, self.k = app, app.C, app.f, app.k
        self.items, self.master, self.area, self.others, self.on_create, self.art = items, master, list(area), others, on_create, art
        self.arr, self.hist, self.page, self.sel, self.notes, self.drag = arr, [], 0, None, list(notes), None
        self.key, self.name, self.verb = sheets.key(master), name, verb
        self.pics, self.job, self.last, self.view, self.boxes, self.filling = {}, None, None, None, [], False    # pics: each drawing as one smooth picture
        C = self.C
        w = tk.Toplevel(app.root, bg=C["bg"])
        self.w = w
        w.title("Arrange layouts")
        w.transient(app.root)
        W, H = int(1120 * self.k), int(720 * self.k)
        w.geometry(f"{min(W, w.winfo_screenwidth() - 40)}x{min(H, w.winfo_screenheight() - 80)}+{int(40 * self.k)}+{int(20 * self.k)}")
        w.minsize(int(900 * self.k), int(560 * self.k))
        self.per, self.sep = tk.StringVar(value=str(arr.get("per_page", "Auto"))), tk.BooleanVar(value=bool(arr.get("separate", True)))
        bar = tk.Frame(w, bg=C["card"], highlightthickness=1, highlightbackground=C["line"])
        bar.pack(fill="x", padx=14, pady=(12, 8))
        row = tk.Frame(bar, bg=C["card"])
        row.pack(fill="x", padx=10, pady=8)
        tk.Label(row, text="Drawings per page", font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(side="left")
        box = ttk.Combobox(row, textvariable=self.per, values=PER, state="readonly", width=5, font=self.f["b"])
        box.pack(side="left", padx=(6, 12))
        box.bind("<<ComboboxSelected>>", lambda _: self.arrange_again())
        app.check(row, "Keep types on separate pages", self.sep, self.arrange_again).pack(side="left", padx=(0, 12))
        for text, cmd in (("Arrange again", self.arrange_again), ("Undo", self.undo), ("Center", lambda: self.tidy(pg.centre)),
                          ("Space evenly", lambda: self.tidy(pg.space_evenly)), ("Take off sheets", self.take_off)):
            app.button(row, text, cmd, small=True).pack(side="left", padx=3)
        row = tk.Frame(bar, bg=C["card"])                     # names and IDs of all pages
        row.pack(fill="x", padx=10, pady=(0, 8))
        self.name_rule, self.id_rule = tk.StringVar(value=arr.get("name_rule") or name), tk.StringVar(value=arr.get("id_rule", ""))
        self.first, self.page_name, self.page_id = tk.StringVar(value=str(arr.get("first", 1))), tk.StringVar(), tk.StringVar()
        self._field(row, "Name of all pages", self.name_rule, 30)
        self._field(row, "ID", self.id_rule, 11)
        self._field(row, "First number", self.first, 4, True)
        tk.Label(row, text="# = page number (## = 01), <type> = Plans, Elevations ...  Empty ID: Archicad numbers it.", font=self.f["s"], bg=C["card"],
                 fg=C["faint"]).pack(side="left")
        for v in (self.name_rule, self.id_rule, self.first):
            v.trace_add("write", lambda *_: self._ruled())
        self.top = tk.Label(bar, font=self.f["s"], bg=C["card"], fg=C["muted"], anchor="w", justify="left", wraplength=int(1060 * self.k))
        self.top.pack(fill="x", padx=10, pady=(0, 8))
        foot = tk.Frame(w, bg=C["bg"])
        foot.pack(side="bottom", fill="x", padx=14, pady=(8, 12))
        self.msg = tk.Label(foot, font=self.f["bb"], bg=C["bg"], anchor="w", justify="left", wraplength=int(700 * self.k))
        self.msg.pack(side="left", fill="x", expand=True)
        self.go = app.button(foot, "Create", self.create, main=True)
        self.go.pack(side="right")
        app.button(foot, "Cancel", self.w.destroy).pack(side="right", padx=8)
        body = tk.Frame(w, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=14)
        side = tk.Frame(body, bg=C["card"], width=int(180 * self.k), highlightthickness=1, highlightbackground=C["line"])
        side.pack(side="left", fill="y", padx=(0, 12))
        side.pack_propagate(False)
        self.tray = tk.Frame(side, bg=C["card"])
        self.tray.pack(side="bottom", fill="x", padx=8, pady=8)
        row = tk.Frame(side, bg=C["card"])                    # the page buttons stand at the pages
        row.pack(side="top", fill="x", padx=8, pady=(8, 2))
        for text, cmd in (("+ Add", self.add_page), ("Delete", self.del_page), ("\u25B2", lambda: self.shift(-1)), ("\u25BC", lambda: self.shift(1))):
            b = app.button(row, text, cmd, small=True)
            b.configure(padx=5)
            b.pack(side="left", padx=(0, 4))
        self.th = tk.Canvas(side, bg=C["card"], highlightthickness=0)
        self.th.pack(fill="both", expand=True)
        self.th.bind("<Button-1>", self._thumb_click)
        self.th.bind("<MouseWheel>", lambda e: self.th.yview_scroll(-e.delta // 120, "units"))
        left = tk.Frame(body, bg=C["card"], highlightthickness=1, highlightbackground=C["line"])
        left.pack(side="left", fill="both", expand=True)
        row = tk.Frame(left, bg=C["card"])                    # name and ID of the page shown
        row.pack(fill="x", padx=10, pady=6)
        self.page_no = tk.Label(row, font=self.f["bb"], bg=C["card"], fg=C["text"])
        self.page_no.pack(side="left", padx=(0, 10))
        self.page_boxes = [self._field(row, "Name", self.page_name, 34), self._field(row, "ID", self.page_id, 11)]
        self.page_rule = app.button(row, "Same as the others", self._unname, small=True)
        self.page_auto = tk.Label(row, font=self.f["s"], bg=C["card"], fg=C["faint"])
        self.page_auto.pack(side="left")
        self.page_name.trace_add("write", lambda *_: self._typed("name", self.page_name))
        self.page_id.trace_add("write", lambda *_: self._typed("id", self.page_id))
        for b in self.page_boxes:
            b.bind("<FocusOut>", lambda _: self._fill())
        self.cv = tk.Canvas(left, bg="#E9E9E6", highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Configure>", lambda _: self._later())
        self.cv.bind("<Button-1>", self._press)
        self.cv.bind("<B1-Motion>", self._move)
        self.cv.bind("<ButtonRelease-1>", self._drop)
        w.bind("<Delete>", lambda e: self._typing(e) or self.take_off())      # Delete in a text field deletes text, not a drawing
        w.bind("<Control-z>", lambda e: self._typing(e) or self.undo())
        self.refresh()

    # ---- names and IDs -----------------------------------------------------------------------------------------
    def _field(self, row, text, var, width, spin=False):
        C = self.C
        tk.Label(row, text=text, font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(side="left")
        if spin:
            e = ttk.Spinbox(row, from_=1, to=999, textvariable=var, width=width, font=self.f["b"])
        else:
            e = tk.Entry(row, textvariable=var, width=width, font=self.f["b"], relief="flat", bg=C["bg"], fg=C["text"], highlightthickness=1,
                         highlightbackground=C["line"], highlightcolor=C["accent"], disabledbackground=C["card"])
        e.pack(side="left", padx=(6, 12), ipady=2)
        return e

    @staticmethod
    def _typing(e):
        return isinstance(e.widget, (tk.Entry, ttk.Entry))    # a Spinbox and a Combobox are ttk Entries too

    def _rules(self, arr):
        """The rules in the fields, into an arrangement."""
        first = self.first.get().strip()
        arr["name_rule"], arr["id_rule"], arr["first"] = self.name_rule.get().strip() or self.name, self.id_rule.get().strip(), int(first) if first.isdigit() else 1
        return arr

    def _ruled(self):
        self.arr = self._rules(dict(self.arr))
        self._named()

    def _typed(self, what, var):
        """The name or ID of the page shown was typed: it holds for this page only, an empty one follows the rule again."""
        if not self.filling and self.arr["pages"]:
            text = var.get()
            if text.strip() == pg.titles(self.arr, self.items, self.name, plain=True)[self.page][what == "id"]:
                text = ""
            self.arr = pg.set_title(self.arr, self.page, what, text)
            self._named(False)

    def _unname(self):
        for what in ("name", "id"):
            self.arr = pg.set_title(self.arr, self.page, what, "")
        self._named()

    def _named(self, fill=True):
        if fill:
            self._fill()
        self._own_look()
        self._state()
        self._thumbs()

    def _fill(self):
        """The fields of the page shown."""
        n = len(self.arr["pages"])
        name, i = pg.titles(self.arr, self.items, self.name)[self.page] if n else ("", "")
        self.filling = True
        for b in self.page_boxes:
            b.configure(state="normal")
        self.page_name.set(name)
        self.page_id.set(i)
        for b in self.page_boxes:
            b.configure(state="normal" if n else "disabled")
        self.filling = False
        self.page_no.configure(text=f"Page {self.page + 1} of {n}" if n else "No pages")
        self._own_look()

    def _own_look(self):
        own = self.arr.get("own", [])
        if self.page < len(own) and own[self.page]:
            self.page_rule.pack(side="left", padx=(0, 10), before=self.page_auto)
        else:
            self.page_rule.pack_forget()
        self.page_auto.configure(text="" if self.page_id.get().strip() or not self.arr["pages"] else "Archicad numbers this page")

    # ---- state -------------------------------------------------------------------------------------------------
    def _set(self, arr, page=None):
        self.hist = (self.hist + [self.arr])[-50:]
        self.arr = arr
        if page is not None:
            self.page = page
        self.page = min(self.page, max(len(arr["pages"]) - 1, 0))
        self.refresh()

    def undo(self):
        if self.hist:
            self.arr, self.notes = self._rules(self.hist.pop()), []
            self.page = min(self.page, max(len(self.arr["pages"]) - 1, 0))
            self.refresh()

    def arrange_again(self):
        n = self.per.get()
        arr, left = pg.auto(self.items, self.area, self.key, None if n == "Auto" else int(n), self.sep.get(), self.others)
        self.notes = [f"{a}: {b}" for a, b in left]
        self._set(self._rules(arr), 0)

    def add_page(self):
        self._set(pg.add_page(self.arr, self.page + 1 if self.arr["pages"] else 0), self.page + 1 if self.arr["pages"] else 0)

    def del_page(self):
        if not self.arr["pages"]:
            return
        n, i = len(self.arr["pages"][self.page]), self.page
        self.notes = [f"Page {i + 1} deleted. Its {n} drawing{'s are' if n > 1 else ' is'} under Not placed. Undo brings the page back."] if n else []
        self._set(pg.drop_page(self.arr, i))

    def tidy(self, rule):
        """Center or Space evenly, on the page shown."""
        if self.arr["pages"] and self.arr["pages"][self.page]:
            try:
                self.notes = []
                self._set(rule(self.arr, self.items, self.area, self.page))
            except ValueError as e:
                self.top.configure(text=f"{e}.", fg=self.C["bad"])

    def shift(self, d):
        j = self.page + d
        if 0 <= j < len(self.arr["pages"]):
            self._set(pg.move_page(self.arr, self.page, j), j)

    def take_off(self):
        if self.arr["pages"] and self.sel and any(p["name"] == self.sel for p in self.arr["pages"][self.page]):
            self._set(pg.to_tray(self.arr, self.sel))
            self.sel = None

    def put_back(self, name, page=None, at=None):
        if not self.arr["pages"]:
            self._set(pg.add_page(self.arr), 0)
        page = self.page if page is None else page
        if at is not None and not self._clash(name, page, *at):
            self._set(pg.move(self.arr, name, page, *at), page)
            return
        arr, i = pg.restore(self.arr, self.items, self.area, name, page)
        self._set(arr, i)

    def _clash(self, name, page, x, y):
        a = pg.move(self.arr, name, page, x, y)
        return any(name in p[2] for p in pg.problems(a, self.items, self.area) if p[0] == page)

    def create(self):
        self.arr["per_page"] = self.per.get() if self.per.get() == "Auto" else int(self.per.get())
        self.arr["separate"] = self.sep.get()
        self.arr.pop("stale", None)
        self._rules(self.arr)
        self.w.destroy()
        self.on_create(pg.finished(self.arr), self.arr)

    # ---- painting ----------------------------------------------------------------------------------------------
    def refresh(self):
        self.probs = pg.problems(self.arr, self.items, self.area)
        self._state()
        self.top.configure(text=" ".join(self.notes[:4]) or "Drag a drawing to move it, or onto a page on the left to move it there. It snaps to edges, centres and equal "
                           "distances; hold Shift to move freely. The blue name tags are only in this preview.", fg=self.C["muted"] if not self.arr.get("stale") else self.C["bad"])
        self._fill()
        self._tray()
        self.paint()
        self._thumbs()

    def _state(self):
        """The line at the bottom and the main button."""
        probs = self.probs
        n, bad = len(self.arr["pages"]), pg.reasons(probs)
        C = self.C
        placed = sum(len(p) for p in self.arr["pages"])
        text = [f"{placed} drawings on {n} page{'s' * (n != 1)}"] + ([f"{len(self.arr['tray'])} not placed"] if self.arr["tray"] else [])
        if bad:
            self.msg.configure(text=bad + " Move it, or take it off the sheets.", fg=C["bad"])
        elif not n:
            self.msg.configure(text="No pages yet: add a page or arrange again.", fg=C["bad"])
        else:
            self.msg.configure(text=", ".join(text), fg=C["ok"] if not self.arr["tray"] else C["muted"])
        big, words = sheets.misfits([self.items[t] for t in self.arr["tray"]], self.area, self.master["name"], self.others)
        self.big = set(big)
        if words and not bad:
            self.msg.configure(text=words, fg=C["bad"])
        twice = pg.same_id(pg.titles(self.arr, self.items, self.name))
        if twice and not bad:
            self.msg.configure(text=f"Two pages have the ID {twice}. Give each its own, or use # in the ID.", fg=C["bad"])
        ok = not bad and n > 0 and not twice
        self.go.configure(text=f"{self.verb} {n} layout{'s' * (n != 1)}", state="normal" if ok else "disabled", bg=C["accent"] if ok else C["line"],
                          highlightbackground=C["accent"] if ok else C["line"])

    def _tray(self):
        for c in self.tray.winfo_children():
            c.destroy()
        tk.Label(self.tray, text="Not placed", font=self.f["bb"], bg=self.C["card"], fg=self.C["text"]).pack(anchor="w")
        if not self.arr["tray"]:
            tk.Label(self.tray, text="(none)", font=self.f["s"], bg=self.C["card"], fg=self.C["faint"]).pack(anchor="w")
        for n in self.arr["tray"]:
            v = self.items[n]
            big = n in self.big
            c = tk.Label(self.tray, text=f"{n}\n1:{v['scale']}  {v['w']:.0f} x {v['h']:.0f} mm" + ("\ntoo big for this page" if big else ""), font=self.f["s"],
                         bg="#FBE4E4" if big else self.C["accent_soft"], fg=self.C["bad"] if big else self.C["text"],
                         justify="left", anchor="w", padx=6, pady=3, cursor="hand2", wraplength=int(150 * self.k))
            c.pack(fill="x", pady=2)
            c.bind("<Double-Button-1>", lambda _, n=n: self.put_back(n))
            c.bind("<B1-Motion>", lambda e, n=n: self._target(e, n))
            c.bind("<ButtonRelease-1>", lambda e, n=n: self._chip_drop(e, n))
        if self.arr["tray"]:
            tk.Label(self.tray, text="Double-click, or drag onto a page", font=self.f["s"], bg=self.C["card"], fg=self.C["faint"], wraplength=int(150 * self.k),
                     justify="left").pack(anchor="w")

    def _under(self, e):
        """The strip or the page under the pointer, by position: asking Windows fails when another program floats above."""
        for c in (self.th, self.cv):
            if 0 <= e.x_root - c.winfo_rootx() < c.winfo_width() and 0 <= e.y_root - c.winfo_rooty() < c.winfo_height():
                return c
        return None

    def _chip_drop(self, e, name):
        under = self._under(e)
        if under is self.cv:
            x, y = self._mm(e.x_root - self.cv.winfo_rootx(), e.y_root - self.cv.winfo_rooty())
            v = self.items[name]
            self.put_back(name, self.page, pg.snap(self._with(name), self.items, self.area, self.page, name, x - v["w"] / 2, y - v["h"] / 2))
        elif under is self.th:
            i = self._thumb_at(e.y_root - self.th.winfo_rooty())
            if i is not None:
                self._to_thumb(name, i)

    def _with(self, name):
        a = pg._copy(self.arr)
        a["pages"][self.page].append({"name": name, "x": 0, "y": 0})
        return a

    def _map(self):
        if not self.master:
            return None
        pw, ph = self.master["size"]
        W, H = max(self.cv.winfo_width(), 50), max(self.cv.winfo_height(), 50)
        k = min((W - 24) / pw, (H - 24) / ph)
        return (W - pw * k) / 2, (H - ph * k) / 2, k, pw, ph

    def _mm(self, px, py):
        ox, oy, k, pw, ph = self._map()
        return (px - ox) / k, ph - (py - oy) / k

    def _later(self):
        """While the window is being resized: paint once it stands still."""
        if self.job:
            self.w.after_cancel(self.job)
        self.job = self.w.after(70, self.paint)

    def _picture(self, name, k):
        """A drawing at k pixels per mm as one smooth picture, made once and kept until the size changes. None: no GDI+ here."""
        v = self.items[name]
        w, h = max(round(v["w"] * k), 1), max(round(v["h"] * k), 1)
        if self.pics.get(name, (0, 0))[:2] != (w, h):
            s = raster.sheet(w, h)
            if s is None:
                return None
            if not (self.art and self.art(s, name, lambda x, y: (x * k, h - y * k), k, "")):
                s.create_text(6, 6, anchor="nw", text=f"{name}\n1:{v['scale']}   {v['w']:.0f} x {v['h']:.0f} mm", font=(self.f["s"][0], -round(12 * self.k)), fill=self.C["muted"])
            self.pics[name] = w, h, s.image(self.cv)
        return self.pics[name][2]

    def paint(self):
        self.job = None
        c, C = self.cv, self.C
        c.delete("all")
        m = self._map()
        if not self.arr["pages"]:
            c.create_text(c.winfo_width() / 2, c.winfo_height() / 2, text="No pages. Add a page, or Arrange again.", font=self.f["b"], fill=C["muted"])
            return
        ox, oy, k, pw, ph = m
        self.view = m
        X, Y = (lambda x: ox + x * k), (lambda y: oy + (ph - y) * k)                      # noqa: E731
        c.create_rectangle(X(0), Y(ph), X(pw), Y(0), fill="#FFFFFF", outline=C["faint"])
        for b in self.master["boxes"]:
            if b[4] != "Hotspot" and b[:4] != list(self.master.get("frame") or ()):
                c.create_rectangle(X(b[0]), Y(b[3]), X(b[2]), Y(b[1]), fill="#EDEDEA", outline="#B4B4AE")
        if self.master.get("frame"):
            f = self.master["frame"]
            c.create_rectangle(X(f[0]), Y(f[3]), X(f[2]), Y(f[1]), outline=C["muted"], dash=(3, 2))
        a = self.area
        c.create_rectangle(X(a[0]), Y(a[3]), X(a[2]), Y(a[1]), outline=C["accent"], dash=(6, 3), width=2)
        bad = pg.bad_names(self.probs, self.page)
        self.boxes = []
        for i, p in enumerate(self.arr["pages"][self.page]):
            v = self.items[p["name"]]
            red = p["name"] in bad
            tag = f"d{i}"
            pic = self._picture(p["name"], k)
            if pic:
                c.create_image(X(p["x"]), Y(p["y"] + v["h"]), image=pic, anchor="nw", tags=tag)
            else:
                c.create_rectangle(X(p["x"]), Y(p["y"] + v["h"]), X(p["x"] + v["w"]), Y(p["y"]), fill="#FFFFFF", outline="", tags=tag)
            got = bool(pic)
            if self.art and not got:
                got = self.art(c, p["name"], lambda x, y, p=p: (X(p["x"] + x), Y(p["y"] + y)), k, tag)
            if not got:
                c.create_text(X(p["x"]) + 6, Y(p["y"] + v["h"]) + 6, anchor="nw", text=f"{p['name']}\n1:{v['scale']}   {v['w']:.0f} x {v['h']:.0f} mm", font=self.f["s"],
                              fill=C["muted"], tags=tag)
            sel = p["name"] == self.sel
            c.create_rectangle(X(p["x"]), Y(p["y"] + v["h"]), X(p["x"] + v["w"]), Y(p["y"]), outline=C["bad"] if red else C["accent"] if sel else "#9A9A94",
                               width=3 if red or sel else 1, tags=tag)
            self.boxes.append((p["name"], tag))
            self._tag(X(p["x"]), Y(p["y"]), f"{p['name']}  1:{v['scale']}", C["bad"] if red else C["accent"], tag)
        c.create_text(10, 8, anchor="nw", text=f"{self.master['name']}   free area {a[2] - a[0]:.0f} x {a[3] - a[1]:.0f} mm",
                      font=self.f["bb"], fill=C["text"])

    def _tag(self, x, y, text, fill, tag):
        """The name of a drawing, just under it. Preview only: nothing of it goes to Archicad."""
        t = self.cv.create_text(x + 5, y + 2, anchor="nw", text=text, font=self.f["s"], fill="#FFFFFF", tags=tag)
        b = self.cv.bbox(t)
        self.cv.tag_lower(self.cv.create_rectangle(x, y, b[2] + 5, b[3] + 1, fill=fill, outline="", tags=tag), t)

    def _guides(self, guides):
        """The lines a drawing snapped to while it is dragged, each with its reason."""
        self.cv.delete("guide")
        ox, oy, k, pw, ph = self.view
        for axis, at, word in guides:
            if axis == "x":
                q = ox + at * k
                self.cv.create_line(q, oy, q, oy + ph * k, fill="#D6247F", dash=(4, 3), tags="guide")
                self.cv.create_text(q + 4, oy + ph * k - 4, anchor="sw", text=word, font=self.f["s"], fill="#D6247F", tags="guide")
            else:
                q = oy + (ph - at) * k
                self.cv.create_line(ox, q, ox + pw * k, q, fill="#D6247F", dash=(4, 3), tags="guide")
                self.cv.create_text(ox + pw * k - 4, q - 2, anchor="se", text=word, font=self.f["s"], fill="#D6247F", tags="guide")

    def _target(self, e, name):
        """While a drawing is over the strip: the page it would go to is marked. Near the top or bottom the strip scrolls."""
        self.th.delete("target")
        if self._under(e) is not self.th:
            return
        py = e.y_root - self.th.winfo_rooty()
        if py < 24 or py > self.th.winfo_height() - 24:
            self.th.yview_scroll(-1 if py < 24 else 1, "units")
        i = self._thumb_at(py)
        w = int(150 * self.k)
        if i == len(self.arr["pages"]):
            a, b, text = *self.th_new, f"{name}: new page"
        elif i is not None:
            a, b, text = self.th_rows[i][0], self.th_rows[i][1] - 20, f"{name} to page {i + 1}"
        else:
            return
        self.th.create_rectangle(10, a, 10 + w, b, outline="#D6247F", width=3, tags="target")
        t = self.th.create_text(10 + w / 2, (a + b) / 2, text=text, font=self.f["bb"], fill="#FFFFFF", width=w - 12, justify="center", tags="target")
        q = self.th.bbox(t)
        self.th.tag_lower(self.th.create_rectangle(q[0] - 5, q[1] - 3, q[2] + 5, q[3] + 3, fill="#D6247F", outline="", tags="target"), t)

    def _to_thumb(self, name, i):
        """Drop on the strip: on page i, or on the New page tile under the last one."""
        arr = pg.add_page(self.arr) if i == len(self.arr["pages"]) else self.arr
        self.notes = []
        self._set(pg.put_on(arr, self.items, self.area, name, i), i)

    def _thumb_h(self, w):
        return w * self.master["size"][1] / self.master["size"][0] if self.master else w

    def _thumbs(self):
        c, C = self.th, self.C
        c.delete("all")
        w = int(150 * self.k)
        self.th_rows, y = [], 8
        pw, ph = self.master["size"]
        names = pg.titles(self.arr, self.items, self.name)
        for i, page in enumerate(self.arr["pages"]):
            h = self._thumb_h(w)
            s = w / pw
            on = i == self.page
            c.create_rectangle(10, y, 10 + w, y + h, fill="#FFFFFF", outline=C["accent"] if on else C["faint"], width=3 if on else 1)
            a = self.area
            c.create_rectangle(10 + a[0] * s, y + (ph - a[3]) * s, 10 + a[2] * s, y + (ph - a[1]) * s, outline=C["accent_soft"], dash=(3, 2))
            bad = pg.bad_names(self.probs, i)
            for p in page:
                v = self.items[p["name"]]
                c.create_rectangle(10 + p["x"] * s, y + (ph - p["y"] - v["h"]) * s, 10 + (p["x"] + v["w"]) * s, y + (ph - p["y"]) * s,
                                   fill="#F2C9C9" if p["name"] in bad else "#C9D8EE", outline=C["bad"] if p["name"] in bad else C["accent"])
                c.create_text(10 + (p["x"] + v["w"] / 2) * s, y + (ph - p["y"] - v["h"] / 2) * s, text=p["name"], font=self.f["s"], fill=C["text"],
                              width=max(v["w"] * s - 2, 30), justify="center")
            c.create_text(10, y + h + 3, anchor="nw", text=self._short(f"{names[i][1] or i + 1}  {names[i][0]}", w), font=self.f["s"], fill=C["text"])
            self.th_rows.append((y, y + h + 20))
            y += h + 26
        self.th_new = (y, y + int(38 * self.k))               # click it, or drop a drawing on it
        c.create_rectangle(10, *self.th_new[:1], 10 + w, self.th_new[1], outline=C["muted"], dash=(4, 3))
        c.create_text(10 + w / 2, sum(self.th_new) / 2, text="+ New page", font=self.f["b"], fill=C["muted"])
        y = self.th_new[1] + 8
        c.configure(scrollregion=(0, 0, 1, y))

    def _short(self, text, w):
        """Cut to the width of a thumbnail."""
        n = int(w / (6 * self.k))
        return text if len(text) <= n else text[:n - 3] + "..."

    def _thumb_at(self, py):
        py = self.th.canvasy(py)
        if self.th_new[0] <= py <= self.th_new[1]:
            return len(self.arr["pages"])
        return next((i for i, (a, b) in enumerate(self.th_rows) if a <= py <= b), None)

    def _thumb_click(self, e):
        i = self._thumb_at(e.y)
        if i == len(self.arr["pages"]):
            self._set(pg.add_page(self.arr), i)
        elif i is not None:
            self.page, self.sel = i, None
            self.refresh()

    # ---- moving a drawing --------------------------------------------------------------------------------------
    def _hit(self, e):
        if not self.arr["pages"]:
            return None
        x, y = self._mm(e.x, e.y)
        for p in reversed(self.arr["pages"][self.page]):
            v = self.items[p["name"]]
            if p["x"] <= x <= p["x"] + v["w"] and p["y"] <= y <= p["y"] + v["h"]:
                return p, x, y
        return None

    def _press(self, e):
        h = self._hit(e)
        self.drag = None
        old = self.sel
        self.sel = h[0]["name"] if h else None
        if h:
            self.drag = {"name": h[0]["name"], "dx": h[1] - h[0]["x"], "dy": h[2] - h[0]["y"], "at": (h[0]["x"], h[0]["y"]), "now": (h[0]["x"], h[0]["y"]), "moved": False}
        if old != self.sel:
            self.paint()
            self._thumbs()

    def _move(self, e):
        """The mouse sends more steps than the screen shows: only the newest is worked out."""
        if self.drag:
            if self.last is None:
                self.w.after(12, self._step)
            self.last = e

    def _step(self):
        d, e, self.last = self.drag, self.last, None
        if not d or not e:
            return
        x, y = self._mm(e.x, e.y)
        nx, ny, guides = x - d["dx"], y - d["dy"], []
        over = self._under(e) is self.cv
        if over and not e.state & 1:                          # Shift: no snapping
            nx, ny, guides = pg.snap_guides(self.arr, self.items, self.area, self.page, d["name"], nx, ny)
        ox, oy, k, *_ = self.view
        i = next(i for i, (n, _) in enumerate(self.boxes) if n == d["name"])
        self.cv.move(self.boxes[i][1], (nx - d["now"][0]) * k, -(ny - d["now"][1]) * k)
        d["now"], d["moved"] = (nx, ny), True
        self._guides(guides)
        self._target(e, d["name"])

    def _drop(self, e):
        self._step()
        d, self.drag = self.drag, None
        self.cv.delete("guide")
        self.th.delete("target")
        if not d or not d["moved"]:
            return
        under = self._under(e)
        if under is self.th:
            i = self._thumb_at(e.y_root - self.th.winfo_rooty())
            if i is not None and i != self.page:
                return self._to_thumb(d["name"], i)
        if under is not self.cv:                              # let go beside the page: back to where it was
            return self.paint()
        self.notes = []
        self._set(pg.move(self.arr, d["name"], self.page, *d["now"]))
