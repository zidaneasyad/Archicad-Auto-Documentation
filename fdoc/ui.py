"""The window. tkinter only, so it runs from the Tapir menu without installing anything."""
from __future__ import annotations

import hashlib
import json
import math
import queue
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from . import arrange, draw, ifcset, read, sheets
from . import pages as pg
from .editor import Editor
try:                                                          # the isometric tool needs the Dialog Surfer add-on in Archicad:
    from . import iso                                         # the build without it leaves fdoc/iso.py out
except ImportError:
    iso = None
from .frame import SIDES, Model, Shown, View, bridge
from .tapir import Tapir, TapirError

CORNERS = iso.CORNERS if iso else ()                     # isometric 3D Documents: (name, azimuth from the front)

C = {"bg": "#F4F4F2", "card": "#FFFFFF", "line": "#DEDEDA", "text": "#1E1E1C", "muted": "#6B6B66", "faint": "#A3A39C",
     "accent": "#1F5FBF", "accent_soft": "#E4EDF9", "ok": "#2E7D4F", "bad": "#C62828", "paper": "#FFFFFF"}
TONES = (("glass", "#D9E8EC"), ("water", "#E9E9E9"), ("steel", "#A8A8A8"), ("metal", "#A8A8A8"), ("stone", "#F2EEE0"),
         ("ply", "#E6DED8"), ("wood", "#E6DED8"), ("timber", "#E6DED8"), ("cladding", "#E9E3DA"))
CUT = {"#D9E8EC": "#A9CBD4", "#E9E9E9": "#CFCFCF", "#A8A8A8": "#848484", "#F2EEE0": "#DCD3BC", "#E6DED8": "#C0AFA2",
       "#E9E3DA": "#C9BCA8", "#EEEEEC": "#CFCFCA"}
SCALES = ("1:2", "1:5", "1:10", "1:20", "1:25", "1:50", "1:100", "1:200")
TEXTS = read.SAMPLES.parent / "labels"
MASTERS = read.SAMPLES.parents[1] / "config" / "masters_sample.json"       # four masters as read once, for the preview without Archicad
VIEWMAP, BOTH = "View Map only", "View Map and layouts"
REASONS = ("", "Read a selection to draw it in Archicad", "Not drawn in Archicad yet")
SETTINGS = read.SAMPLES.parent / "settings.json"                        # last choices; used again when the project has them
WANT = {"dimension": ("Dimension",), "radial": ("Rad. Dimension",), "angle": ("Angle Dimension",), "level": ("Elevation Dimension", "Dimension"), "label": ("Label - Text", "Label"),
        "units": ("Plain Millimeter",), "dim_layer": ("FDOC - Dimensions",), "label_layer": ("FDOC - Labels",),
        "layer_combination": ("FDOC - Object",), "graphic_override": ("FDOC - As Modelled",),                    # one per project, the model as it is
        "mvo": ("05 Sections and Elevations",), "pen_set": ("05 Detailing",)}


def tone(material):
    m = material.lower()
    return next((c for k, c in TONES if k in m), "#EEEEEC")



def _doc_name(parts) -> str:
    """A name for the documentation set: what the parts' element IDs share (N3DR-WTABLE2-G00-003 -> WTABLE2), else "Object"."""
    import os, re
    ids = [p.get("id") or "" for p in parts]
    common = os.path.commonprefix(ids) if ids and all(ids) else ""
    words = [w for w in re.split(r"[-_ .]+", common) if len(w) > 2 and not re.fullmatch(r"[A-Z]?\d+", w)]
    return f"{words[-1] if words else 'Object'} Documentation"

class App:
    def __init__(self, root: tk.Tk, port: int | None = None):
        self.root, self.port, self.C = root, port, C
        self.model, self.parts, self.styles, self.views, self.rows = None, [], {}, [], []
        self.around, self.live, self.back = None, None, {}    # what stands nearby: None = not read yet
        self.shown, self.drawn, self.tab, self.source, self.combos = {}, {}, "Top", "", []
        self.projects, self.inbox, self.drag, self.job = [], queue.Queue(), None, None
        self.zoom, self.pan, self.grab = 1.0, (0.0, 0.0), None
        self.loading = False
        self.masters, self.area, self.areas, self.ifc_targets = [], None, {}, [read.FURNITURE]
        self.picked = self.sketch = None                      # the selected line, and the line being drawn
        root.title("FDOC - Furniture Auto Documentation")
        root.configure(bg=C["bg"])
        self.k = root.winfo_fpixels("1i") / 96                # screen scaling
        w, h = int(1240 * self.k), int(800 * self.k)
        root.geometry(f"{min(w, root.winfo_screenwidth() - 40)}x{min(h, root.winfo_screenheight() - 90)}+20+10")
        root.minsize(int(980 * self.k), int(620 * self.k))
        self._fonts()
        self._vars()
        self._top()
        self._bottom()
        body = tk.Frame(root, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=14)
        self._side(body)
        self._stage(body)
        self.root.after(80, self._poll)
        self._bg(Tapir.open_projects, self._got_projects)

    # ---- look --------------------------------------------------------------------------------------------------
    def _fonts(self):
        f = "Segoe UI"
        self.f = {"h": (f, 11, "bold"), "b": (f, 10), "bb": (f, 10, "bold"), "s": (f, 9), "t": (f, 13, "bold")}
        self.paper_font = "Arial Narrow" if "Arial Narrow" in tkfont.families() else "Arial"
        self.ruler = tkfont.Font(family=self.paper_font, size=-1000)
        self.widths = {}
        s = ttk.Style()
        s.theme_use("clam")
        for name, colour in (("FDOC", C["accent"]), ("FDOC.Done", C["ok"]), ("FDOC.Stopped", C["bad"])):
            s.configure(f"{name}.Horizontal.TProgressbar", background=colour, troughcolor=C["card"], bordercolor=C["line"],
                        lightcolor=colour, darkcolor=colour, thickness=8)
        s.configure("TCombobox", fieldbackground=C["card"], background=C["card"], bordercolor=C["line"], lightcolor=C["card"],
                    darkcolor=C["card"], arrowcolor=C["muted"], foreground=C["text"], padding=4, arrowsize=14)
        s.map("TCombobox", fieldbackground=[("readonly", C["card"])], selectbackground=[("readonly", C["card"])],
              selectforeground=[("readonly", C["text"])], bordercolor=[("focus", C["accent"])])
        s.configure("TSpinbox", fieldbackground=C["card"], background=C["card"], bordercolor=C["line"], lightcolor=C["card"],
                    darkcolor=C["card"], arrowcolor=C["muted"], padding=4)
        s.configure("TCheckbutton", background=C["card"], foreground=C["text"], font=self.f["b"], focuscolor=C["card"])
        s.map("TCheckbutton", background=[("active", C["card"])])
        s.configure("Vertical.TScrollbar", background=C["bg"], troughcolor=C["card"], bordercolor=C["card"], arrowcolor=C["faint"])
        self.root.option_add("*TCombobox*Listbox.font", self.f["b"])
        n = int(17 * self.k)
        self.box_img = {}
        for on in (False, True):
            img = tk.PhotoImage(width=n, height=n)
            img.put(C["accent"] if on else C["faint"], to=(0, 0, n, n))
            if on:                                            # a tick, drawn as two strokes
                for i in range(int(n * .62)):
                    t = i / (n * .62)
                    x = n * (.22 + .56 * t)
                    y = n * (.5 + (x / n - .22)) if x < n * .42 else n * (.7 - (x / n - .42) * 1.15)
                    img.put("#FFFFFF", to=(int(x), int(y), int(x) + max(2, n // 8), int(y) + max(2, n // 8)))
            else:
                img.put(C["card"], to=(1, 1, n - 1, n - 1))
            self.box_img[on] = img

    def check(self, master, text, var, cmd):
        return tk.Checkbutton(master, text="  " + text if text else "", variable=var, command=cmd, image=self.box_img[False],
                              selectimage=self.box_img[True], compound="left", indicatoron=False, relief="flat", offrelief="flat",
                              overrelief="flat", bd=0, bg=C["card"], selectcolor=C["card"], activebackground=C["card"], fg=C["text"],
                              font=self.f["b"], cursor="hand2", highlightthickness=1, highlightbackground=C["card"],
                              highlightcolor=C["accent"])

    def wide(self, text):
        """Printed width in mm: the real font, with Archicad's text height taken as the height of a capital."""
        if text not in self.widths:
            self.widths[text] = self.ruler.measure(text) / 1000 / 0.716
        return self.widths[text] * self.text_mm()

    def _vars(self):
        self.v = {k: tk.StringVar() for k in (*WANT, "scale", "text", "pen", "around", "round", "per_story", "dest", "master", "isos", "doc_name", "per_page", "separate")}
        self.v["per_page"].set("Auto")
        self.v["separate"].set("1")
        self.v["dest"].set(VIEWMAP)
        self.v["round"].set("1")
        self.v["per_story"].set("1")
        self.iso_on = {n: tk.BooleanVar(value=True) for n, _ in CORNERS}   # each isometric corner on or off
        self.v["around"].set("0")
        self.v["scale"].set("1:10")
        self.v["text"].set("2.8")                             # Arial Narrow 2.8 mm on paper, as the P25003 detail sheets
        self.v["pen"].set("1")
        try:
            cfg = json.loads(SETTINGS.read_text("utf-8"))
            self.areas = cfg.get("areas", {})
            if "dest" not in cfg and cfg.get("sheets") == "1":      # the old checkbox "Also put the views on A4 sheets"
                self.v["dest"].set(BOTH)
            old = {"text": ("2.0",), "graphic_override": ("FDOC - Furniture Detail", "No Overrides"),
                   "layer_combination": ("FDOC - Furniture", "FDOC - Object Documentation", "FDOC - Standard Test")}  # earlier defaults, not choices
            for k, x in cfg.items():
                if k in ("layer_combination", "graphic_override"):
                    continue                                  # always FDOC's own, one each per project
                if k in self.v and x not in old.get(k, ()):
                    self.v[k].set(x)
        except (OSError, ValueError):
            pass                                              # first start
        for k in self.v:
            if k != "scale":                                  # the scale is suggested for every piece
                self.v[k].trace_add("write", lambda *_: self._remember())
        for k in ("scale", "text", "round"):
            self.v[k].trace_add("write", lambda *_: self._later(self.refresh, 60))
        self.v["master"].trace_add("write", lambda *_: self._master_changed())
        self.v["doc_name"].trace_add("write", lambda *_: self._draw_ready())

    def _remember(self):
        if not self.loading:
            SETTINGS.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS.write_text(json.dumps({**{k: x.get() for k, x in self.v.items() if k != "scale"}, "areas": self.areas}, indent=1), "utf-8")

    def text_mm(self):
        try:
            return min(max(float(self.v["text"].get()), 1.0), 5.0)
        except ValueError:
            return 2.0

    def button(self, master, text, cmd, main=False, small=False):
        return tk.Button(master, text=text, command=cmd, relief="flat", bd=0, cursor="hand2",
                         font=self.f["s" if small else "bb" if main else "b"], bg=C["accent"] if main else C["bg"] if small else C["card"],
                         fg="#FFFFFF" if main else C["text"], activebackground=C["accent_soft"], activeforeground=C["text"],
                         disabledforeground=C["muted"], padx=10 if small else 14, pady=3 if small else 6, highlightthickness=1,
                         highlightbackground=C["accent"] if main else C["line"], highlightcolor=C["accent"])

    # ---- frame of the window ----------------------------------------------------------------------------------
    def _top(self):
        bar = tk.Frame(self.root, bg=C["bg"])
        bar.pack(fill="x", padx=14, pady=(12, 8))
        tk.Label(bar, text="FDOC", font=self.f["t"], bg=C["bg"], fg=C["text"]).pack(side="left")
        self.status = tk.Label(bar, text="Looking for Archicad...", font=self.f["b"], bg=C["bg"], fg=C["muted"])
        self.status.pack(side="left", padx=14)
        self.button(bar, "Read selection", self.read_selection, main=True).pack(side="right")
        self.sample_btn = self.button(bar, "Open sample", self._sample_menu)
        self.sample_btn.pack(side="right", padx=8)
        self.project = ttk.Combobox(bar, state="readonly", width=16, font=self.f["b"])
        self.project.pack(side="right")
        tk.Label(bar, text="Project", font=self.f["s"], bg=C["bg"], fg=C["muted"]).pack(side="right", padx=6)

    def _bottom(self):
        bar = tk.Frame(self.root, bg=C["bg"])
        bar.pack(fill="x", side="bottom", padx=14, pady=(8, 12))
        self.result = tk.Label(bar, font=self.f["bb"], bg=C["bg"], fg=C["muted"], anchor="w")
        self.result.pack(side="left")
        self.more = self.button(bar, "Show notes", self._list, small=True)
        self.draw_btn = self.button(bar, "Draw in Archicad", self.draw_all, main=True)
        self.draw_btn.pack(side="right")
        self.layout_btn = self.button(bar, "Layout preview", self.create_layouts)
        self.layout_btn.pack(side="right", padx=(0, 8))
        tk.Entry(bar, textvariable=self.v["doc_name"], width=18, font=self.f["b"], relief="flat", bg=C["card"], fg=C["text"],
                 highlightthickness=1, highlightbackground=C["line"], highlightcolor=C["accent"]).pack(side="right", padx=(0, 8), ipady=4)
        tk.Label(bar, text="View Map folder", font=self.f["s"], bg=C["bg"], fg=C["muted"]).pack(side="right", padx=(10, 6))
        self.draw_note = tk.Label(bar, text="", font=self.f["s"], bg=C["bg"], fg=C["muted"])
        self.draw_note.pack(side="right", padx=10)
        self.progress = ttk.Progressbar(bar, length=80, mode="determinate", maximum=100, style="FDOC.Horizontal.TProgressbar")
        self.progress.pack(side="right", padx=(10, 0))
        self._draw_ready()

    def _stage(self, body):
        left = tk.Frame(body, bg=C["card"], highlightthickness=1, highlightbackground=C["line"])
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))
        self.tabs = tk.Frame(left, bg=C["card"])
        self.tabs.pack(fill="x", padx=8, pady=(6, 0))
        tk.Frame(left, bg=C["line"], height=1).pack(fill="x")
        self.hint = tk.Label(left, font=self.f["s"], bg=C["card"], fg=C["muted"], anchor="w")
        self.hint.pack(side="bottom", fill="x", padx=12, pady=6)
        self.cv = tk.Canvas(left, bg=C["paper"], highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Configure>", lambda _: self.paint())
        self.cv.bind("<Button-1>", self._press)
        self.cv.bind("<B1-Motion>", self._move)
        self.cv.bind("<ButtonRelease-1>", self._drop)
        self.cv.bind("<MouseWheel>", self._zoom)
        self.cv.bind("<Double-Button-1>", self._double)
        self.cv.bind("<Motion>", self._hover)
        self.cv.bind("<Delete>", lambda _: self.picked and self.remove(self.picked))
        self.root.bind("<Escape>", lambda _: self._stop_sketch())

    def _side(self, body):
        side = tk.Frame(body, bg=C["bg"], width=int(352 * self.k))
        side.pack(side="right", fill="y")
        side.pack_propagate(False)
        seg = tk.Frame(side, bg=C["bg"])
        seg.pack(fill="x", pady=(0, 8))
        self.pages, self.seg = {}, {}
        for n in ("Views and style", "Layouts", "Label texts", "View settings"):
            b = tk.Button(seg, text=n, relief="flat", bd=0, font=self.f["b"], padx=8, pady=6, cursor="hand2",
                          command=lambda n=n: self.page(n))
            b.pack(side="left", expand=True, fill="x")
            self.seg[n] = b
            self.pages[n] = tk.Frame(side, bg=C["bg"])
        p = self.pages["Views and style"]
        st = self.card(p, "Style", side="bottom")
        for pair in ((("Dimension", "dimension"), ("Level", "level")), (("Radius", "radial"), ("Angle", "angle")), (("Label", "label"),)):
            r = tk.Frame(st, bg=C["card"])
            r.pack(fill="x")
            for i, (text, key) in enumerate(pair):
                c = tk.Frame(r, bg=C["card"])
                c.pack(side="left", fill="x", expand=True, padx=(8 if i else 0, 0))
                self.combo(c, text, key)
                self.combos[-1][1].configure(width=10)
        r = tk.Frame(st, bg=C["card"])
        r.pack(fill="x", pady=(8, 0))
        for text, key, w, kind in (("Text mm", "text", 4, (1.0, 5.0, .25)), ("Pen", "pen", 3, (1, 255, 1)), ("Scale", "scale", 5, SCALES),
                                   ("Round to mm", "round", 4, ("1", "0.5", "0.1"))):
            c = tk.Frame(r, bg=C["card"])
            c.pack(side="left", padx=(0, 10))
            tk.Label(c, text=text, font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(anchor="w")
            if not isinstance(kind[0], str):
                ttk.Spinbox(c, from_=kind[0], to=kind[1], increment=kind[2], textvariable=self.v[key], width=w, font=self.f["b"]).pack()
            else:
                ttk.Combobox(c, values=kind, textvariable=self.v[key], width=w, state="readonly", font=self.f["b"]).pack()
        ic = self.card(p, "")
        row = tk.Frame(ic, bg=C["card"])
        row.pack(fill="x")
        tk.Label(row, text="IFC type", font=self.f["h"], bg=C["card"], fg=C["text"]).pack(side="left")
        self.ifc_var = tk.StringVar()
        self.ifc_box = ttk.Combobox(row, textvariable=self.ifc_var, state="readonly", font=self.f["b"], width=24)
        self.ifc_box.pack(side="right")
        self.ifc_box.bind("<<ComboboxSelected>>", lambda _: self._ifc_changed())
        self.ifc_line = tk.Label(ic, font=self.f["s"], bg=C["card"], fg=C["muted"], justify="left", anchor="w", wraplength=int(296 * self.k))
        self.ifc_line.pack(fill="x", pady=(4, 0))
        self.ifc_warn = tk.Label(ic, font=self.f["s"], bg=C["card"], fg=C["muted"], justify="left", anchor="w", wraplength=int(296 * self.k))
        self.ifc_warn.pack(fill="x")
        self.ifc_undo = self.button(ic, "Undo the IFC change", self.undo_ifc, small=True)
        vw = self.card(p, "Views", expand=True)
        add = tk.Frame(vw, bg=C["card"])
        add.pack(side="bottom", fill="x", pady=(8, 0))
        self.button(add, "+ Elevation", lambda: self.start_sketch("elevation"), small=True).pack(side="left")
        self.button(add, "+ Section", lambda: self.start_sketch("section"), small=True).pack(side="left", padx=6)
        self.button(add, "+ Detail", self.start_detail, small=True).pack(side="left")
        self.button(add, "Turn front", self.turn_front, small=True).pack(side="right")
        self.check(vw, "Show surroundings behind the furniture", self.v["around"], self._around_changed).pack(
            side="bottom", anchor="w", pady=(8, 0))
        self.check(vw, "A plan for each story", self.v["per_story"], self._plans_changed).pack(side="bottom", anchor="w", pady=(8, 0))
        self.view_list = self.scroller(vw)
        ly = self.card(self.pages["Layouts"], "Layouts")
        tk.Label(ly, text="Send drawings to", font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(anchor="w", pady=(0, 1))
        ttk.Combobox(ly, textvariable=self.v["dest"], values=(VIEWMAP, BOTH), state="readonly", font=self.f["b"]).pack(fill="x")
        tk.Label(ly, text="Master layout", font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(anchor="w", pady=(8, 1))
        self.master_box = ttk.Combobox(ly, textvariable=self.v["master"], state="readonly", font=self.f["b"])
        self.master_box.pack(fill="x")
        self.fit_warn = tk.Label(ly, font=self.f["b"], bg=C["card"], fg=C["bad"], justify="left", anchor="w", wraplength=int(300 * self.k))
        self.fit_warn.pack(fill="x", pady=(8, 0))
        self.lay_cv = tk.Canvas(ly, bg=C["card"], height=int(190 * self.k), highlightthickness=1, highlightbackground=C["line"])
        self.lay_cv.pack(fill="x", pady=(10, 0))
        for ev, fn in (("<Configure>", lambda _: self._lay_paint()), ("<Button-1>", self._lay_press), ("<B1-Motion>", self._lay_move),
                       ("<ButtonRelease-1>", self._lay_drop), ("<Motion>", self._lay_hover)):
            self.lay_cv.bind(ev, fn)
        row = tk.Frame(ly, bg=C["card"])
        row.pack(fill="x", pady=(8, 0))
        self.button(row, "Reset area", self._lay_reset, small=True).pack(side="right")
        self.lay_info = tk.Label(row, font=self.f["s"], bg=C["card"], fg=C["muted"], justify="left", anchor="w", wraplength=int(210 * self.k))
        self.lay_info.pack(side="left", fill="x", expand=True)
        tk.Label(ly, text="Grey: what the master already holds. Blue: where views go; drag its edges. Layout preview arranges the "
                          "pages, before or after drawing.", font=self.f["s"], bg=C["card"], fg=C["muted"],
                 justify="left", wraplength=int(296 * self.k)).pack(anchor="w", pady=(8, 0))
        lt = self.card(self.pages["Label texts"], "Label texts", expand=True)
        tk.Label(lt, text="Materials come from the model. Type what a part is for and it is written inside that part, or beside it "
                          "when there is no room.", font=self.f["s"], bg=C["card"], fg=C["muted"], justify="left",
                 wraplength=int(310 * self.k)).pack(anchor="w", pady=(0, 6))
        self.label_list = self.scroller(lt)
        vs = self.card(self.pages["View settings"], "Saved view")
        for text, key in (("Layer combination", "layer_combination"), ("Graphic override", "graphic_override"),
                          ("Model view options", "mvo"), ("Pen set", "pen_set"), ("Units", "units")):
            self.combo(vs, text, key)
        ly = self.card(self.pages["View settings"], "Annotation layers")
        self.combo(ly, "Dimensions and levels", "dim_layer", "layer")
        self.combo(ly, "Labels", "label_layer", "layer")
        self.page("Views and style")

    def card(self, master, title, expand=False, side="top"):
        o = tk.Frame(master, bg=C["card"], highlightthickness=1, highlightbackground=C["line"])
        o.pack(fill="both" if expand else "x", expand=expand, side=side, pady=(0, 10) if side == "top" else 0)
        i = tk.Frame(o, bg=C["card"])
        i.pack(fill="both", expand=True, padx=14, pady=12)
        if title:
            tk.Label(i, text=title, font=self.f["h"], bg=C["card"], fg=C["text"]).pack(anchor="w", pady=(0, 6))
        return i

    def combo(self, master, text, key, source=None):
        tk.Label(master, text=text, font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(anchor="w", pady=(4, 1))
        b = ttk.Combobox(master, textvariable=self.v[key], state="readonly", font=self.f["b"])
        b.pack(fill="x")
        b.source = source or {"level": "dimension"}.get(key, key)
        self.combos.append((key, b))

    def scroller(self, master):
        box = tk.Frame(master, bg=C["card"])
        box.pack(fill="both", expand=True)
        cv = tk.Canvas(box, bg=C["card"], highlightthickness=0, height=10, width=10)
        bar = ttk.Scrollbar(box, orient="vertical", command=cv.yview)
        inner = tk.Frame(cv, bg=C["card"])
        item = cv.create_window(0, 0, anchor="nw", window=inner)

        def fit(_=None):
            cv.itemconfigure(item, width=cv.winfo_width())
            cv.configure(scrollregion=(0, 0, 1, inner.winfo_reqheight()))
            if inner.winfo_reqheight() > cv.winfo_height() + 2:
                bar.pack(side="right", fill="y")
            else:
                bar.pack_forget()
        cv.configure(yscrollcommand=bar.set)
        cv.pack(side="left", fill="both", expand=True)
        cv.bind("<Configure>", fit)
        inner.bind("<Configure>", fit)

        def wheel(e):
            if inner.winfo_reqheight() > cv.winfo_height():
                cv.yview_scroll(-e.delta // 120, "units")
        box.bind("<Enter>", lambda _: self.root.bind_all("<MouseWheel>", wheel))
        box.bind("<Leave>", lambda _: self.root.unbind_all("<MouseWheel>"))
        return inner

    def page(self, name):
        for n, f in self.pages.items():
            f.pack_forget()
            on = n == name
            self.seg[n].configure(bg=C["accent_soft"] if on else C["bg"], fg=C["accent"] if on else C["muted"],
                                  activebackground=C["accent_soft"])
        self.pages[name].pack(fill="both", expand=True)

    # ---- reading ----------------------------------------------------------------------------------------------
    def _bg(self, work, done):
        """Archicad can take seconds to answer; the window must not freeze meanwhile."""
        def run():
            try:
                r = (done, work(), None)
            except Exception as e:                            # shown in the status line
                r = (done, None, e)
            self.inbox.put(r)
        threading.Thread(target=run, daemon=True).start()

    def _poll(self):
        while not self.inbox.empty():
            done, value, err = self.inbox.get()
            if err:
                self.status.configure(text=str(err)[:120], fg=C["bad"])
                if self.progress["value"] and self.progress["value"] < 100:
                    self.progress.configure(style="FDOC.Stopped.Horizontal.TProgressbar")      # red: stopped
                    self.draw_note.configure(text="Stopped: see the status line", fg=C["bad"])
            else:
                done(value)
        self.root.after(80, self._poll)

    def _got_projects(self, found):
        self.projects = found
        self.project.configure(values=[n for _, n in found])
        pick = next((n for p, n in found if p == self.port), None) or (found[0][1] if len(found) == 1 else None)
        if pick:
            self.project.set(pick)
        if not self.model:
            self.status.configure(fg=C["muted"], text="Select furniture in Archicad, then Read selection" if pick else
                                  "Pick a project, then Read selection" if found else "Archicad is not open. You can open a sample")

    def read_selection(self):
        port = next((p for p, n in self.projects if n == self.project.get()), None)
        if not port:
            self.status.configure(text="Pick an open Archicad project first", fg=C["bad"])
            return
        name = self.project.get()
        self.status.configure(text=f"Reading the selection in {name}...", fg=C["muted"])

        def work():
            ac = Tapir(port=port, timeout=120)
            p = read.selection(ac)
            try:
                found = sheets.masters(ac)
            except Exception:                                 # layouts are optional: the blank master still works
                found = [sheets.blank()]
            try:
                targets = ifcset.available(ac)
            except Exception:
                targets = [read.FURNITURE]
            return p, read.styles(ac), read.around(ac, p) if want else None, found, targets
        want = self.v["around"].get() == "1"

        def done(r):
            self.load(*r[:3], f"Project {name}")
            self._set_masters(r[3])
            self.ifc_targets = r[4]
            self.live, self.live_name = port, name
            self._ifc_refresh()
            self._draw_ready()
        self._bg(work, done)

    def _around_changed(self):
        """Elements nearby are only read from Archicad when they are asked for: a large project takes a while."""
        if self.v["around"].get() == "1" and self.around is None and self.live and self.model:
            port, mine = self.live, self.parts
            self.status.configure(text="Reading what stands around it...", fg=C["muted"])

            def done(found):
                if self.parts is mine:
                    self.around, self.back = found, {}
                    self.model = Model(mine, self.model.turn, found)
                    self._size_line()
                    self.refresh()
            self._bg(lambda: read.around(Tapir(port=port, timeout=120), mine), done)
        self.refresh()

    def _size_line(self):
        w, d, h = self.model.size
        self.status.configure(fg=C["muted"], text=f"{self.source}    {len(self.parts)} elements    {w:.0f} x {d:.0f} x {h:.0f} mm")

    def _sample_menu(self):
        m = tk.Menu(self.root, tearoff=0, font=self.f["b"], bg=C["card"], fg=C["text"], activebackground=C["accent_soft"],
                    activeforeground=C["text"])
        for n in read.samples():
            m.add_command(label=n, command=lambda n=n: self.load(*read.load_sample(n), f"Sample {n}"))
        m.tk_popup(self.sample_btn.winfo_rootx(), self.sample_btn.winfo_rooty() + self.sample_btn.winfo_height())

    def load(self, parts, styles, around, source, turn=None):
        self.parts, self.styles, self.source, self.around, self.live, self.back = parts, styles, source, around, None, {}
        self.model = Model(parts, turn, around)
        self._set_masters(self._sample_masters())
        self._ifc_refresh(True)
        self.v["doc_name"].set(_doc_name(parts))
        self.loading = True                                   # filling the lists is not a choice of the user
        for key, b in self.combos:
            names = styles.get(b.source, [])
            if styles.get("layer_shows") is not None:          # FDOC's own, made when drawing if the project has none yet
                own = {"layer_combination": "FDOC - Object", "dim_layer": "FDOC - Dimensions", "label_layer": "FDOC - Labels",
                       "graphic_override": "FDOC - As Modelled"}.get(key)
                names = [own] + [n for n in names if n != own] if own else names
            b.configure(values=names)
            if self.v[key].get() not in names:
                pick = next((w for w in WANT[key] if w in names), None)
                if not pick and key == "layer_combination" and styles.get("layer_shows"):
                    pick = self._best_layers(names, styles)
                self.v[key].set(pick or (names[0] if names else ""))
        self.loading = False
        self.views = [View(n, "elevation", d) for n, d in SIDES.items()]
        (w, d, _), m = self.model.size, .07 * max(self.model.size[:2])
        x, y = self.model.suggest_cut(0), self.model.suggest_cut(1)
        self.views += [View.by_line("Section A", "section", (-m, y), (w + m, y), 1),
                       View.by_line("Section B", "section", (x, -m), (x, d + m), -1)]
        self.views += self._plan_views()
        self.picked = self.sketch = None
        self.shown, self.tab = {}, "Top"
        self._unit_cuts()
        self._label_rows()
        self.v["scale"].set(f"1:{arrange.best_scale(self.model.size)}")
        self._size_line()
        self._view_rows()
        self.refresh()
        self._draw_ready()

    def _best_layers(self, names, styles):
        """The project's own layer combination that shows most of the selection, and the dimension and label layers."""
        on = {n: set(styles["layer_shows"].get(n, ())) for n in names}
        mine = [styles["layer_names"].get(str(p.get("layer")), "") for p in self.parts]

        def score(n):
            return sum(q in on[n] for q in mine) + len(mine) * ((self.v["dim_layer"].get() in on[n]) + .5 * (self.v["label_layer"].get() in on[n]))
        return max(names, key=score)

    def _plan_views(self):
        """One plan, or with "A plan for each story" one per story the object reaches into, cut like Archicad cuts it."""
        cp = self.styles.get("cut_plane") or {"cut": 1100.0, "below": 0.0}
        found = self.model.story_plans(self.styles.get("stories") or [], cp["cut"], cp["below"])
        if self.v["per_story"].get() != "1" or len(found) < 2:
            h = self.model.plan_cut()
            return [View("Plan", "plan", cut=h and -h)]
        out, seen = [], set()
        for name, i, h, floor in found:
            n = f"Plan {name}" if f"Plan {name}" not in seen else f"Plan {name} {i}"
            seen.add(n)
            v = View(n, "plan", cut=h and -h)
            v.story, v.floor, v.only = i, floor, self.model.on_story(i, h)
            out.append(v)
        return out

    def _plans_changed(self):
        if not self.model:
            return
        self.views = [v for v in self.views if v.kind != "plan" or v.parent] + self._plan_views()
        if self.tab not in [v.name for v in self.views]:
            self.tab = "Top"
        self._view_rows()
        self.refresh()

    def _title(self):
        return self.v["doc_name"].get().strip() or _doc_name(self.parts)

    def _btn(self, b, ok, main=False):
        b.configure(state="normal" if ok else "disabled", bg=C["accent"] if ok and main else C["card"] if ok else C["line"],
                    highlightbackground=C["accent"] if ok else C["line"], cursor="hand2" if ok else "arrow")

    def _draw_ready(self):
        ok = bool(self.model and getattr(self, "live", None))
        lay = ok and draw.drawn_for(self.model, self.live_name, self._title())
        self._btn(self.draw_btn, ok, True)
        self._btn(self.layout_btn, ok)
        if hasattr(self, "ifc_undo"):
            self._ifc_undo_button()
        if not getattr(self, "drawing", False) and self.draw_note.cget("text") in REASONS:
            self.draw_note.configure(text=REASONS[1] if not ok else "" if lay else REASONS[2], fg=C["muted"])

    def _job(self):
        """Start a background job that shows progress; returns the `tell` for it (safe to call from the thread)."""
        self.drawing = True
        self.progress.configure(value=1, style="FDOC.Horizontal.TProgressbar")

        def tell(t, p=None):
            def show(_):
                self.draw_note.configure(text=t)
                if p is not None:
                    self.progress.configure(value=100 * p)
            self.inbox.put((show, None, None))
        return tell

    @staticmethod
    def _layout_text(r):
        n = r.get("sheets", 0)
        return f"{r.get('placed', 0)} drawings on {n} layout{'s' * (n != 1)} ({r.get('master')})" + (f", {r['left']} not placed" if r.get("left") else "")

    def _others(self, m):
        """Free areas of the other masters, for the advice when a view does not fit."""
        out = []
        for o in self.masters:
            if o is not m:
                a = self.areas.get(sheets.key(o)) or sheets.default_area(o)
                out.append({"name": o["name"], "w": a[2] - a[0], "h": a[3] - a[1]})
        return out

    def _layout_args(self):
        """(master, area, others) from the Layouts card, or None with the reason in the status line."""
        m = self._master()
        if not m or not self.area or (not m["nav"] and m["name"] != sheets.BLANK):
            self.status.configure(text="Pick a master layout of this project first", fg=C["bad"])
            return None
        return m, list(self.area), self._others(m)

    def create_layouts(self):
        """Opens the window where the pages are arranged; nothing is made in Archicad until its Create button. Before the
        first draw it shows the views as they will be drawn, and Create draws them first."""
        if not (self.model and self.live) or getattr(self, "drawing", False):
            return
        args = self._layout_args()
        if not args:
            return
        try:
            title = self._title()
            ready = draw.drawn_for(self.model, self.live_name, title)
            rule = draw.layout_label(title, self.live_name) + " #"
            views, saved = draw.layout_state(self.model, self.live_name, title) if ready else (self._planned(), None)
        except (TapirError, ValueError) as e:
            self.status.configure(text=str(e)[:140], fg=C["bad"])
            return
        if not views:
            self.status.configure(text="Switch on a view first", fg=C["bad"])
            return
        m, area, others = args
        items = {v["name"]: v for v in views}
        key = sheets.key(m)
        if saved:
            arr, notes = pg.reconcile(saved, items, area, key)
        else:
            n = self.v["per_page"].get()
            arr, left = pg.auto(items, area, key, None if n == "Auto" else int(n), self.v["separate"].get() == "1", others)
            notes = [f"{a}: {b}" for a, b in left]
        if ready:
            new = [v.name for v in self.views if v.on and not v.parent and v.name in self.drawn and v.name not in items]
            notes += [f"Not drawn yet: {', '.join(new)}. Draw in Archicad adds them."] if new else []
        port, name, title, model = self.live, self.live_name, self._title(), self.model
        names = {k: self.v[k].get() for k in ("dim_layer", "label_layer")}

        def go(pages, final, before=()):
            self.v["per_page"].set(str(final["per_page"]))
            self.v["separate"].set("1" if final["separate"] else "0")
            titles = pg.titles(final, items, rule)
            tell = self._job()
            self.draw_note.configure(text=f"Making layouts on {m['name']} in {name}...", fg=C["muted"])

            def done(r):
                self.drawing = False
                self.draw_problems = r["failed"] = [*before, *r["failed"]]
                self.draw_note.configure(text=self._layout_text(r) + (f", {len(r['failed'])} problems (Show notes)" if r["failed"] else ""),
                                         fg=C["bad"] if r["failed"] else C["ok"])
                self.progress.configure(value=100, style="FDOC.Done.Horizontal.TProgressbar")

            def work():
                try:
                    return draw.layouts_only(Tapir(port=port, timeout=180), model, name, title, m, area, others, tell, names, pages, final, titles)
                finally:
                    self.drawing = False
            self._bg(work, done)
        first = lambda pages, final: self.draw_all(then=lambda bad: go(pages, final, bad))      # noqa: E731
        self.editor = Editor(self, items, m, area, arr, notes, others, go if ready else first, self._art, rule, "Create" if ready else "Draw and create")

    def _planned(self):
        """The views that Draw in Archicad would make now, isometrics included, with their sizes on paper."""
        out = draw.planned(self.model, [(v, *self.drawn[v.name]) for v in self.views if v.on and v.name in self.drawn and not v.parent])
        for n in [n for n, _ in CORNERS if self.iso_on[n].get()] if out else []:
            _, lay, scale, _ = self._iso_view(n)
            w = lay["window"]
            out.append({"name": n, "kind": "iso", "scale": scale, "w": (w[2] - w[0]) * 1000 / scale, "h": (w[3] - w[1]) * 1000 / scale, "floor": None, "window": w})
        return out

    def _art(self, cv, name, pt, z, tag):
        """The real linework of a view in memory, for the layout window. False when the view is not in memory."""
        if name in dict(CORNERS):
            view = self._iso_view(name)
            w, s = view[1]["window"], view[2] / 1000
            self._iso_art(cv, view, lambda p: pt((p[0] - w[0]) / s, (p[1] - w[1]) / s), z, tag)
            return True
        got = self.drawn.get(name)
        if not got:
            return False
        g, d = got
        x0, y0 = d.extent[:2]
        P, turn = (lambda x, y: pt(x - x0, y - y0)), 0.0                                       # noqa: E731
        if g.view.kind == "plan":                             # Archicad's plan keeps the piece turned as it stands in the project
            fr, k = draw.Frame(self.model, g.view, g), d.scale / 1000
            w, turn = draw._window(fr, g, d), math.degrees(self.model.angle)

            def P(x, y):
                a, b = fr.to(g.u0 + x * d.scale, g.v0 + y * d.scale)
                return pt((a - w[0]) / k, (b - w[1]) / k)
        self._body(g, lambda u, v: P((u - g.u0) / d.scale, (v - g.v0) / d.scale), max(1, round(.3 * z)), cv, tag)
        for q in d.lines:
            cv.create_line(*P(*q.a), *P(*q.b), fill=C["text"], tags=tag)
        for x, y in d.ticks:
            cv.create_line(*P(x - .75, y - .75), *P(x + .75, y + .75), fill=C["text"], tags=tag)
        for (x, y), (dx, dy) in d.arrows:
            cv.create_polygon(*P(x, y), *P(x + 1.8 * dx - .4 * dy, y + 1.8 * dy + .4 * dx), *P(x + 1.8 * dx + .4 * dy, y + 1.8 * dy - .4 * dx), fill=C["text"], tags=tag)
        for x, y in d.dots:
            cv.create_oval(*P(x - .5, y + .5), *P(x + .5, y - .5), fill=C["text"], outline="", tags=tag)
        for x, y in d.levels:
            cv.create_polygon(*P(x, y), *P(x - 1.3, y + 2.2), *P(x + 1.3, y + 2.2), fill=C["text"], tags=tag)
        th, size = self.text_mm(), -round(self.text_mm() / .716 * z)
        if size <= -4:
            for t in d.texts:
                left = t.kind == "label" and t.x > d.size[0]      # as _paint_view: labels beside the object start at their leader
                cv.create_text(*P(t.x - t.w / 2 if left else t.x, t.y), text=t.text, fill=C["text"], font=(self.paper_font, size), justify="left" if left else "center",
                               anchor="w" if left else "center", angle=90 - (90 - (90 if t.upright else 0) - turn) % 180, tags=tag)
        return True

    def draw_all(self, then=None):
        """Every view that is on goes into Archicad: its Section, Elevation or story plan, a saved view, the dimensions,
        then, if asked, the views on layouts. A second run replaces what the first one made, and nothing else.
        `then`: makes the pages arranged before the draw, with the problems so far; without it the layout window opens."""
        if not (self.model and self.live) or getattr(self, "drawing", False):
            return
        port, name = self.live, self.live_name
        todo = [(v, *self.drawn[v.name]) for v in self.views if v.on and v.name in self.drawn and not v.parent]
        names = {k: self.v[k].get() for k in ("layer_combination", "graphic_override", "mvo", "pen_set", "units", "dim_layer", "label_layer")}
        look = draw.look(self.text_mm(), int(self.v["pen"].get() or 1))
        isos = tuple(c for c in CORNERS if self.iso_on[c[0]].get())
        both = bool(then) or self.v["dest"].get() == BOTH                      # read here: tkinter values only on the main thread
        if both and not self._layout_args():
            return
        words = self._fit_check() if both and not then else ""
        if words and not messagebox.askyesno("Drawings do not fit the page", words + "\n\nDraw anyway? The views are made; what does not fit stays off "
                                             "the sheets.", icon="warning", default="no", parent=self.root):
            return
        choice = self.ifc_choice()
        ifc = (choice, ifcset.needs(self.parts, choice)) if choice != ifcset.KEEP else None
        mine = self.parts
        title = self._title()
        tell = self._job()
        self.draw_note.configure(text=f"Drawing {len(todo)} views in {name}...", fg=C["muted"])

        def done(r):
            self.drawing = False
            bad = r["failed"] + [f"delete by hand (no API can): 3D Document {d}" for d in r.get("delete_by_hand", [])] + r.get("notes", [])
            bad = bad + [f"{w['view']}: shown {w['shown']} model {w['model']}" for w in r["wrong"]]
            where = ""
            if r.get("ifc_changed"):
                gone = set(r["ifc_changed"])
                for p in mine:
                    if p["guid"] in gone:
                        p["ifc"] = ifcset.wanted(choice)
                self._ifc_changed()
                self.ifc_warn.configure(text=f"{len(gone)} elements classified as {choice}.", fg=C["ok"])
            labels = f", {r['labels']} labels" if r.get("labels") else ""
            self.draw_note.configure(text=f"{r['dimensions']} dimensions{labels} in {r['views']} views{where}, "
                                     + (f"{len(bad)} problems (Show notes)" if bad else "all equal to the model"),
                                     fg=C["bad"] if bad else C["ok"])
            self.draw_problems = bad
            self.progress.configure(value=100, style="FDOC.Done.Horizontal.TProgressbar")   # green: done
            self._draw_ready()
            if then and r["views"]:
                self.root.after(200, lambda: then(bad))
            elif both and r["views"]:
                self.root.after(200, self.create_layouts)             # the window where the pages are arranged

        def work():
            try:
                return draw.draw_all(Tapir(port=port, timeout=180), self.model, todo, names, look, name, tell,
                                     layouts=both, title=title, isos=isos, ifc=ifc)
            finally:
                self.drawing = False
        self._bg(work, done)

    # ---- IFC type ---------------------------------------------------------------------------------------------
    def _ifc_refresh(self, reset=False):
        self.ifc_box.configure(values=[*self.ifc_targets, ifcset.KEEP], state="readonly" if any("ifc" in p for p in self.parts) else "disabled")
        if reset or self.ifc_var.get() not in [*self.ifc_targets, ifcset.KEEP]:
            self.ifc_var.set(read.FURNITURE)                              # always Furniture on a new selection
        self._ifc_changed()

    def ifc_choice(self):
        return self.ifc_var.get() or ifcset.KEEP

    def _ifc_changed(self):
        """Says what will happen when the views are drawn. Choosing here changes nothing in Archicad."""
        if not any("ifc" in p for p in self.parts):
            self.ifc_line.configure(text="IFC type not read: this sample was saved before the type was read." if self.parts else "")
            return
        choice, total = self.ifc_choice(), sum("ifc" in p for p in self.parts)
        show = lambda d: ", ".join(f"{n} {t}" for t, n in sorted(d.items(), key=lambda x: -x[1])[:3]) + (" ..." if len(d) > 3 else "")   # noqa: E731
        held = read.ifc_summary(self.parts, read.EVERYTHING)["types"]
        if choice == ifcset.KEEP:
            text = f"Nothing is changed. The selection holds {show(held)}."
        else:
            n = len(ifcset.needs(self.parts, choice))
            text = f"{n} of {total} elements become {choice} when you draw." if n else f"All {total} elements are already {choice}."
        self.ifc_line.configure(text=text)

    def _ifc_undo_button(self):
        n = draw.has_ifc_record(self.model, self.live_name, self._title()) if getattr(self, "live", None) and self.model else 0
        if n:
            self.ifc_undo.pack(anchor="w", pady=(6, 0))
        else:
            self.ifc_undo.pack_forget()

    def undo_ifc(self):
        if not (self.model and self.live) or getattr(self, "drawing", False):
            return
        port, name, title, model = self.live, self.live_name, self._title(), self.model
        self._job()
        self.draw_note.configure(text="Putting the old classification back...", fg=C["muted"])

        def done(r):
            self.drawing = False
            bad = len(r["failed"])
            self.ifc_warn.configure(text=f"{r['restored']} elements back as they were" + (f", {bad} could not be restored" if bad else ""), fg=C["bad"] if bad else C["ok"])
            self.draw_note.configure(text="")
            self.progress.configure(value=100, style="FDOC.Done.Horizontal.TProgressbar")
            self._read_types()

        def work():
            try:
                return draw.undo_ifc(Tapir(port=port, timeout=120), model, name, title)
            finally:
                self.drawing = False
        self._bg(work, done)

    def _read_types(self):
        """Read the IFC type of the parts again from Archicad (after a change or an undo)."""
        port, parts = self.live, self.parts

        def work():
            ac, out = Tapir(port=port, timeout=120), []
            for i in range(0, len(parts), 50):
                out += ifcset._types(ac, [p["guid"] for p in parts[i:i + 50]])
            return out

        def done(types):
            if self.parts is parts:
                for p, t in zip(parts, types):
                    p["ifc"] = t
                self._ifc_changed()
        self._bg(work, done)

    # ---- layouts ----------------------------------------------------------------------------------------------
    @staticmethod
    def _sample_masters():
        try:
            return [{**m, "nav": None, "db": None} for m in json.loads(MASTERS.read_text("utf-8"))] + [sheets.blank()]
        except (OSError, ValueError):
            return [sheets.blank()]

    def _master(self):
        return next((m for m in self.masters if m["name"] == self.v["master"].get()), None)

    def _set_masters(self, found):
        self.masters = found
        names = [m["name"] for m in found]
        self.master_box.configure(values=names)
        if self.v["master"].get() in names:
            self._master_changed()
        else:
            self.v["master"].set(names[0] if names else "")

    def _master_changed(self):
        m = self._master()
        self.area = list(self.areas.get(sheets.key(m)) or sheets.default_area(m)) if m else None
        self._lay_paint()

    def _lay_reset(self):
        m = self._master()
        if m:
            self.areas.pop(sheets.key(m), None)
            self._remember()
            self._master_changed()

    def _fit_check(self):
        """Warns, before anything is drawn, about views too large for the free area of the chosen master. Returns the sentence or ""."""
        m, words = self._master(), ""
        if m and self.area and self.model:
            views = [{"name": v.name, "scale": d.scale, "w": d.extent[2] - d.extent[0], "h": d.extent[3] - d.extent[1]}
                     for v in self.views if v.on and not v.parent and v.name in self.drawn for d in [self.drawn[v.name][1]]]
            words = sheets.misfits(views, self.area, m["name"], self._others(m))[1]
        self.fit_warn.configure(text=words)
        self.seg["Layouts"].configure(text="Layouts (!)" if words else "Layouts")
        return words

    def _lay_paint(self):
        self._fit_check()
        c = self.lay_cv
        c.delete("all")
        m = self._master()
        if not m:
            self.lay_info.configure(text="No master layouts read yet")
            return
        W, H = max(c.winfo_width(), 50), max(c.winfo_height(), 50)
        pw, ph = m["size"]
        k = min((W - 20) / pw, (H - 20) / ph)
        ox, oy = (W - pw * k) / 2, (H - ph * k) / 2
        self.lay_map = (ox, oy, k, pw, ph)
        X, Y = (lambda x: ox + x * k), (lambda y: oy + (ph - y) * k)                           # noqa: E731
        c.create_rectangle(X(0), Y(ph), X(pw), Y(0), fill=C["paper"], outline=C["faint"])
        for b in m["boxes"]:
            if b[4] != "Hotspot" and b[:4] != list(m["frame"] or ()):
                c.create_rectangle(X(b[0]), Y(b[3]), X(b[2]), Y(b[1]), fill="#E4E4E0", outline="#9A9A94")
        if m.get("frame"):
            f = m["frame"]
            c.create_rectangle(X(f[0]), Y(f[3]), X(f[2]), Y(f[1]), outline=C["muted"], dash=(3, 2))
        if self.area:
            a = self.area
            c.create_rectangle(X(a[0]), Y(a[3]), X(a[2]), Y(a[1]), fill=C["accent"], stipple="gray12", outline=C["accent"], width=2)
            for x, y in ((a[0], (a[1] + a[3]) / 2), (a[2], (a[1] + a[3]) / 2), ((a[0] + a[2]) / 2, a[1]), ((a[0] + a[2]) / 2, a[3])):
                c.create_rectangle(X(x) - 3, Y(y) - 3, X(x) + 3, Y(y) + 3, fill=C["accent"], outline=C["card"])
            mine = sheets.key(m) in self.areas
            self.lay_info.configure(text=f"{m['name']}: {pw:g} x {ph:g} mm. Free area {a[2] - a[0]:.0f} x {a[3] - a[1]:.0f} mm"
                                         + (", adjusted" if mine else ""))

    def _lay_edge(self, e):
        """Which edge of the free area is under the pointer: 0 left, 1 bottom, 2 right, 3 top, or None."""
        if not (self.area and getattr(self, "lay_map", None)):
            return None
        ox, oy, k, pw, ph = self.lay_map
        a, x, y = self.area, (e.x - ox) / k, ph - (e.y - oy) / k
        r = 7 / k
        near = [(abs(x - a[0]), 0, a[1] - r <= y <= a[3] + r), (abs(y - a[1]), 1, a[0] - r <= x <= a[2] + r),
                (abs(x - a[2]), 2, a[1] - r <= y <= a[3] + r), (abs(y - a[3]), 3, a[0] - r <= x <= a[2] + r)]
        hit = [(d, i) for d, i, inside in near if d <= r and inside]
        return min(hit)[1] if hit else None

    def _lay_hover(self, e):
        i = self._lay_edge(e)
        self.lay_cv.configure(cursor="arrow" if i is None else "sb_h_double_arrow" if i in (0, 2) else "sb_v_double_arrow")

    def _lay_press(self, e):
        self.lay_grab = self._lay_edge(e)

    def _lay_move(self, e):
        i = getattr(self, "lay_grab", None)
        if i is None:
            return
        ox, oy, k, pw, ph = self.lay_map
        v, a = ((e.x - ox) / k if i in (0, 2) else ph - (e.y - oy) / k), self.area
        lo, hi = ((0, a[2] - 20), (a[0] + 20, pw), (0, a[3] - 20), (a[1] + 20, ph))[{0: 0, 2: 1, 1: 2, 3: 3}[i]]
        a[i] = round(min(max(v, lo), hi), 1)
        self._lay_paint()

    def _lay_drop(self, _):
        if getattr(self, "lay_grab", None) is not None:
            self.lay_grab = None
            self.areas[sheets.key(self._master())] = list(self.area)
            self._remember()
            self._lay_paint()

    def _unit_cuts(self, most=2):
        """Units beside each other each get a section: shelves and drawers only show when the cut goes through them."""
        found, m = [], .07 * max(self.model.size[:2])
        for v in [v for v in self.views if v.name in ("Front", "Section A")]:
            self.shown[v.key] = g = Shown(self.model, v)
            found += arrange.stacks(g)
        for u0, u1, _ in found:
            have = [v.line[0][0] for v in self.views if v.name.startswith("Section") and v.look[0]]
            if most and not any(u0 < x < u1 for x in have):
                x, most = self.model.suggest_cut(0, u0, u1), most - 1
                names = (f"Section {c}" for c in "CDEFG")
                at = next(i for i, q in enumerate(self.views) if q.kind == "plan")
                self.views.insert(at, View.by_line(self._free(names), "section", (x, -m), (x, self.model.size[1] + m), -1))

    # ---- views ------------------------------------------------------------------------------------------------
    def _view_rows(self):
        for c in self.view_list.winfo_children():
            c.destroy()
        for v in self.views:
            r = tk.Frame(self.view_list, bg=C["card"])
            r.pack(fill="x", pady=1)
            on = tk.BooleanVar(value=v.on)

            def flip(v=v, on=on):
                v.on = on.get()
                if not v.on and self.tab == v.name:
                    self.tab = "Top"
                self.refresh()
            self.check(r, v.name, on, flip).pack(side="left")
            r.on = on                                         # tkinter forgets a variable nobody holds
            if v.kind == "plan" and not v.parent:             # like a floor plan: cut at a height, empty = seen from above
                r.h = h = tk.StringVar(value=f"{-v.cut:.0f}" if v.cut is not None else "")

                def cut(*_, v=v, h=h):
                    try:
                        v.cut = -float(h.get()) - .013 if h.get().strip() else None
                    except ValueError:
                        return                                # still typing
                    self._later(self.refresh)
                h.trace_add("write", cut)
                tk.Entry(r, textvariable=h, width=6, font=self.f["s"], relief="flat", justify="right", bg=C["card"], fg=C["text"],
                         highlightthickness=1, highlightbackground=C["line"], highlightcolor=C["accent"]).pack(side="right", padx=(0, 6))
                tk.Label(r, text="cut at height", font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(side="right", padx=4)
            if v.line or v.parent:
                if v.name not in ("Section A", "Section B"):
                    self._mini(r, "Delete", lambda v=v: self.remove(v))
                if v.line:
                    self._mini(r, "Flip", lambda v=v: self.flip(v))
                v.note = tk.Label(r, font=self.f["s"], bg=C["card"], fg=C["muted"], text=self._cut_note(v))
                v.note.pack(side="right", padx=6)
        for n, _ in CORNERS:                              # isometric 3D Documents, made with Dialog Surfer
            r = tk.Frame(self.view_list, bg=C["card"])
            r.pack(fill="x", pady=1)
            self.check(r, n, self.iso_on[n], self._isos_changed).pack(side="left")
            tk.Label(r, text="3D Document", font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(side="right", padx=6)

    def _mini(self, master, text, cmd):
        tk.Button(master, text=text, command=cmd, relief="flat", bd=0, font=self.f["s"], bg=C["card"], fg=C["accent"],
                  activebackground=C["accent_soft"], activeforeground=C["accent"], cursor="hand2", padx=4, pady=0).pack(side="right")

    def _free(self, names):
        have = {v.name for v in self.views}
        return next(n for n in names if n not in have)

    def start_sketch(self, kind):
        """Draw a new line on the top view: the line first, then the side to look at."""
        if self.model:
            self.show("Top")
            self.sketch, self.picked = {"kind": kind, "a": None, "view": None, "side": False}, None
            self._symbols()
            self.cv.focus_set()

    def start_detail(self):
        """Draw a box on a drawing: that part again, larger, with the small sizes that had no room."""
        if not self.drawn:
            return
        if self.tab not in self.drawn or self._view(self.tab).parent:
            self.show(next(n for n in self.drawn if not self._view(n).parent))
        self.sketch, self.picked = {"kind": "detail", "a": None, "view": None, "side": False}, None
        self.cv.focus_set()
        self.paint()

    def _view(self, name):
        return next(v for v in self.views if v.name == name)

    def _on_view(self, e):
        """Mouse position on a drawing, in mm of that view."""
        ox, oy, z, g, s = self.paper
        return (e.x - ox) / z * s + g.u0, (oy - e.y) / z * s + g.v0

    def _detail_done(self, e):
        k, self.sketch = self.sketch, None
        a, b = k["a"], self._on_view(e)
        box = min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])
        if min(box[2] - box[0], box[3] - box[1]) / self.paper[4] < 3:      # a click, not a box
            self.paint()
            return
        p = self._view(self.tab)
        v = View(self._free(f"Detail {i}" for i in range(1, 99)), p.kind, p.look, p.cut)
        v.parent, v.box = p, box
        self.views.append(v)
        self._view_rows()
        self.refresh()
        if v.name in self.drawn:
            self.show(v.name)
        else:
            self.remove(v)                                    # an empty box

    def _stop_sketch(self):
        if self.sketch:
            self.sketch = None
            self.paint()

    def flip(self, v):
        v.set_line(*v.line, -v.side)
        self.picked = v
        self.refresh()

    def remove(self, v):
        if v in self.views and (v.line or v.parent):
            gone = [v] + [q for q in self.views if q.parent is v]
            self.views = [q for q in self.views if q not in gone]
            self.picked = None
            if self.tab in [q.name for q in gone]:
                self.tab = "Top"
            self._view_rows()
            self.refresh()

    def turn_front(self):
        """Another side becomes the front. Lines stay where they are on the furniture, with their own settings."""
        if not self.model:
            return
        old, self.model = self.model, Model(self.parts, self.model.turn + 1, self.around)

        def moved(p):
            return self.model.local(old.world(p))
        zero = moved((0, 0))
        for v in self.views:
            if v.line:
                v.set_line(*(moved(p) for p in v.line))
        for v in self.views:                                  # a detail stays on the same spot of the furniture
            if v.parent and v.kind == "plan":
                (a, b), (c, d) = moved(v.box[:2]), moved(v.box[2:])
                v.box = min(a, c), min(b, d), max(a, c), max(b, d)
            elif v.parent:
                dx, dy = v.look
                look = tuple(q - o for q, o in zip(moved(v.look), zero))
                if not v.parent.line:                         # the same side now has another name
                    v.parent = next(q for q in self.views if q.kind == "elevation" and not q.line and not q.parent
                                    and math.dist(q.look, look) < .01)
                v.look, v.cut = v.parent.look, v.parent.cut
                u = sorted(v.to_uvw((*moved((x * dy, -x * dx)), 0))[0] for x in (v.box[0], v.box[2]))
                v.box = u[0], v.box[1], u[1], v.box[3]
        self.shown, self.back = {}, {}
        self._size_line()
        self._view_rows()
        self.refresh()

    # ---- label texts ------------------------------------------------------------------------------------------
    def _label_file(self):
        return TEXTS / (hashlib.md5("".join(sorted(p["guid"] for p in self.parts)).encode()).hexdigest()[:12] + ".json")

    def _label_rows(self):
        for c in self.label_list.winfo_children():
            c.destroy()
        saved = json.loads(self._label_file().read_text("utf-8")) if self._label_file().exists() else {}
        by = {}
        for i, p in enumerate(self.model.parts):
            by.setdefault(p["material"], []).append(i)
        self.rows = []

        def row(key, name, text, parts, inside, colour):
            r = tk.Frame(self.label_list, bg=C["card"])
            r.pack(fill="x", pady=3)
            old = saved.get(key, {})
            on, tv = tk.BooleanVar(value=old.get("on", True)), tk.StringVar(value=old.get("text", text))
            head = tk.Frame(r, bg=C["card"])
            head.pack(fill="x")
            tk.Frame(head, bg=colour, width=12, height=12, highlightthickness=1, highlightbackground=C["faint"]).pack(side="left", padx=(0, 6))
            tk.Label(head, text=name, font=self.f["s"], bg=C["card"], fg=C["muted"]).pack(side="left")
            self.check(head, "", on, self._label_changed).pack(side="right")
            e = tk.Entry(r, textvariable=tv, font=self.f["b"], relief="flat", bg=C["card"], fg=C["text"], highlightthickness=1,
                         highlightbackground=C["line"], highlightcolor=C["accent"], insertbackground=C["text"])
            e.pack(fill="x", ipady=3)
            tv.trace_add("write", lambda *_: self._later(self._label_changed))
            self.rows.append({"key": key, "parts": parts, "inside": inside, "on": on, "text": tv})
        for m, ids in sorted(by.items(), key=lambda t: -len(t[1])):
            row("m:" + m, f"Material, {len(ids)} parts", m or "TBC", ids, False, tone(m))

        def size(p):
            return sorted((b - a for a, b in p["box"]), reverse=True)
        big = sorted(range(len(self.model.parts)), key=lambda i: -math.prod(size(self.model.parts[i])))[:12]    # spaces before boards
        for i in big:
            p = self.model.parts[i]
            row("p:" + p["guid"], f"{p['id'].split('-', 2)[-1] or p['type']}   " + " x ".join(f"{x:.0f}" for x in size(p)), "",
                [i], True, tone(p["material"]))

    def _later(self, fn, ms=350):
        if self.job:
            self.root.after_cancel(self.job)
        self.job = self.root.after(ms, fn)

    def _label_changed(self):
        TEXTS.mkdir(parents=True, exist_ok=True)
        self._label_file().write_text(json.dumps({r["key"]: {"on": r["on"].get(), "text": r["text"].get()} for r in self.rows}), "utf-8")
        self.refresh()

    # ---- arranging --------------------------------------------------------------------------------------------
    def refresh(self):
        """Arrange every view that is on. Sections first: they explain the piece, so they keep their chains."""
        self.job = None
        if not self.model:
            return
        scale = int(self.v["scale"].get().split(":")[1])
        labels = [{"text": r["text"].get().strip(), "parts": r["parts"], "inside": r["inside"]} for r in self.rows if r["on"].get()]
        self.drawn, already = {}, set()
        style = {"text_mm": self.text_mm(), "round": float(self.v["round"].get() or 1)}
        for v in sorted(self.views, key=lambda v: (bool(v.parent), ("section", "elevation", "plan").index(v.kind))):
            if v.parent:
                v.follow()
                v.scale = arrange.detail_scale(v.box, scale)
            if not v.on:
                continue
            try:
                g = self.shown.get(v.key) or Shown(self.model, v)
            except ValueError:
                continue
            self.shown[v.key] = g
            if self.v["around"].get() == "1" and self.around and v.kind != "plan" and v.key not in self.back:
                try:
                    self.back[v.key] = Shown(self.model, v, behind=g)
                except ValueError:
                    self.back[v.key] = None                   # nothing stands behind it in this view
            self.drawn[v.name] = (g, arrange.arrange(g, v.scale or scale, [] if v.kind == "plan" else labels, style, self.wide, set() if v.parent else already))
        for v in self.views:
            if v.line or v.parent:
                v.note.configure(text=self._cut_note(v) if not v.on or v.name in self.drawn else "misses the piece")
        bad = sum(len(d.clashes) for _, d in self.drawn.values())
        out = sum(len(d.left_out) for _, d in self.drawn.values())
        self._fit_check()
        self.result.configure(fg=C["bad"] if bad else C["ok"], text=f"{bad} overlaps in {len(self.drawn)} views" +
                              (f"    {out} notes" if out else ""))
        if self.v["around"].get() == "1" and self.around is not None and not any(self.back.get(g.view.key) for g, _ in self.drawn.values()):
            self.result.configure(text=self.result.cget("text") + "    nothing stands around this piece")
        self.more.pack(side="left", padx=10)
        self._tab_row()
        self.paint()

    @staticmethod
    def _cut_note(v):
        if v.parent:
            return f"1:{v.scale} of {v.parent.name}" if v.scale else f"of {v.parent.name}"
        (x0, y0), (x1, y1) = v.line
        if v.kind == "section" and abs(y1 - y0) < .5:
            return f"{y0:.0f} mm from the front"
        if v.kind == "section" and abs(x1 - x0) < .5:
            return f"{x0:.0f} mm from the left"
        return f"{math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180:.0f}\u00b0"

    def _tab_row(self):
        for c in self.tabs.winfo_children():
            c.destroy()
        isos = [n for n, _ in CORNERS if self.iso_on[n].get()] if self.model else []
        for n in ["Top"] + [v.name for v in self.views if v.name in self.drawn] + isos:
            on, bad = n == self.tab, n in self.drawn and self.drawn[n][1].clashes
            f = tk.Frame(self.tabs, bg=C["card"])
            f.pack(side="left")
            tk.Button(f, text=n, relief="flat", bd=0, font=self.f["bb" if on else "b"], bg=C["card"], activebackground=C["accent_soft"],
                      fg=C["bad"] if bad else C["accent"] if on else C["muted"], padx=9, pady=5, cursor="hand2",
                      command=lambda n=n: self.show(n)).pack()
            tk.Frame(f, bg=C["accent"] if on else C["card"], height=2).pack(fill="x")

    def show(self, name):
        if self.sketch and name != self.tab:
            self.sketch = None
        self.tab = name
        self.zoom, self.pan = 1.0, (0.0, 0.0)
        self._tab_row()
        self.paint()

    def _list(self):
        w = tk.Toplevel(self.root, bg=C["card"])
        w.title("Notes: overlaps, and what was left out")
        w.geometry(f"{int(640 * self.k)}x{int(420 * self.k)}")
        t = tk.Text(w, font=self.f["b"], bg=C["card"], fg=C["text"], relief="flat", wrap="word", padx=16, pady=12, spacing1=2)
        t.pack(fill="both", expand=True)
        t.tag_configure("h", font=self.f["bb"], spacing1=10)
        t.tag_configure("bad", foreground=C["bad"])
        for n, (_, d) in self.drawn.items():
            t.insert("end", n + "\n", "h")
            for x in d.clashes:
                t.insert("end", f"Overlap: {x}\n", "bad")
            t.insert("end", "".join(f"{x[0].upper() + x[1:]}\n" for x in d.left_out) or ("" if d.clashes else "Nothing left out\n"))
        if getattr(self, "draw_problems", None):
            t.insert("end", "Drawn in Archicad\n", "h")
            for x in self.draw_problems:
                t.insert("end", x + "\n", "bad")
        t.configure(state="disabled")

    # ---- painting ---------------------------------------------------------------------------------------------
    def paint(self):
        self.cv.delete("all")
        if not self.model:
            self.cv.create_text(self.cv.winfo_width() / 2, self.cv.winfo_height() / 2, fill=C["muted"], font=self.f["b"], justify="center",
                                text="Select a piece of furniture in Archicad\nand click Read selection, or open a sample.")
        elif self.tab in self.drawn:
            self._paint_view(*self.drawn[self.tab])
        elif self.tab in dict(CORNERS):
            self._paint_iso()
        else:
            self._paint_top()

    def _body(self, g, pt, heavy, cv=None, tag=()):
        cv = cv or self.cv
        for i, lp, cut in g.fills:
            c = tone(self.model.parts[i]["material"])
            cv.create_polygon([x for p in lp for x in pt(*p)], fill=CUT[c] if cut else c, outline="", tags=tag)
        for a, b in g.lines:
            cv.create_line(*pt(*a), *pt(*b), fill="#6A6A64", width=1, tags=tag)
        for a, b in g.cut_lines:
            cv.create_line(*pt(*a), *pt(*b), fill="#000000", width=heavy, capstyle="projecting", tags=tag)

    def _paint_view(self, g, d):
        x0, y0, x1, y1 = d.extent
        W, H, m = self.cv.winfo_width(), self.cv.winfo_height(), 26 * self.k
        z = min((W - 2 * m) / (x1 - x0), (H - 2 * m) / (y1 - y0), 6 * self.k) * self.zoom
        if z <= 0:
            return
        ox, oy = (W - z * (x1 - x0)) / 2 - z * x0 + self.pan[0], (H + z * (y1 - y0)) / 2 + z * y0 + self.pan[1]

        def pt(x, y):
            return ox + x * z, oy - y * z
        self.paper = ox, oy, z, g, d.scale
        at = lambda u, v: pt((u - g.u0) / d.scale, (v - g.v0) / d.scale)                                # noqa: E731
        back = self.back.get(g.view.key) if self.v["around"].get() == "1" else None
        if back:                                              # background: pale, and always behind the furniture
            for _, lp, cut in back.fills:
                self.cv.create_polygon([x for p in lp for x in at(*p)], fill="#E6E6E3" if cut else "#F5F5F3", outline="")
            for a, b in back.lines + back.cut_lines:
                self.cv.create_line(*at(*a), *at(*b), fill="#C4C4BF", width=1)
        self._body(g, at, max(2, round(.3 * z)))
        ink = C["text"]
        for q in d.lines:
            self.cv.create_line(*pt(*q.a), *pt(*q.b), fill=C["bad"] if q.bad else ink, width=2 if q.bad else 1)
        for x, y in d.ticks:
            self.cv.create_line(*pt(x - .75, y - .75), *pt(x + .75, y + .75), fill=ink, width=max(1, round(.25 * z)))
        for a, b in d.axes:                                   # centre line of a tube
            self.cv.create_line(*pt(*a), *pt(*b), fill=ink, width=1, dash=(10, 3, 2, 3))
        for v in self.views:
            if v.parent and v.on and v.parent is g.view:      # where a detail was taken
                b = v.box
                self.cv.create_rectangle(*at(b[0], b[3]), *at(b[2], b[1]), outline=C["accent"], width=2, dash=(6, 4))
                x, y = at(b[2], b[3])
                self.cv.create_text(x + 4 * self.k, y - 9 * self.k, text=v.name, anchor="w", fill=C["accent"], font=self.f["bb"])
        for (x, y), (dx, dy) in d.arrows:                     # the point touches the arc
            self.cv.create_polygon(*pt(x, y), *pt(x + 1.8 * dx - .4 * dy, y + 1.8 * dy + .4 * dx),
                                   *pt(x + 1.8 * dx + .4 * dy, y + 1.8 * dy - .4 * dx), fill=ink)
        for x, y in d.dots:
            self.cv.create_oval(*pt(x - .5, y + .5), *pt(x + .5, y - .5), fill=ink, outline="")
        for x, y in d.levels:
            self.cv.create_polygon(*pt(x, y), *pt(x - 1.3, y + 2.2), *pt(x + 1.3, y + 2.2), fill=ink)
        th = self.text_mm()
        size = -max(1, round(th / .716 * z))
        for t in d.texts:
            col, rows = C["bad"] if t.bad else ink, t.text.split("\n")
            if back and (t.kind != "label" or t.x > d.size[0]):
                b = t.box
                self.cv.create_rectangle(*pt(b[0] - .3, b[3] + .3), *pt(b[2] + .3, b[1] - .3), fill=C["paper"], outline="")
            for k, row in enumerate(rows):
                y = t.y + ((len(rows) - 1) / 2 - k) * 1.6 * th
                left = t.kind == "label" and t.x > d.size[0]
                self.cv.create_text(*pt(t.x - t.w / 2 if left else t.x, y), text=row, fill=col, font=(self.paper_font, size),
                                    angle=90 if t.upright else 0, anchor="w" if left else "center")
            if t.bad:
                b = t.box
                self.cv.create_rectangle(*pt(b[0], b[3]), *pt(b[2], b[1]), outline=C["bad"])
        if self.sketch:
            self.hint.configure(text="Draw a box around the part to enlarge: press and drag.  Esc cancels.")
            return
        self.hint.configure(text=f"{self.tab}, 1:{d.scale} on paper.  " + ("Problems are shown in red." if d.clashes else "No overlaps.") +
                            "  Scroll to zoom, drag to move, double-click to fit.")

    def _isos_changed(self):
        if self.tab in dict(CORNERS) and not self.iso_on[self.tab].get():
            self.tab = "Front" if "Front" in self.drawn else "Top"
        self._tab_row()
        self.paint()

    def _iso_view(self, name):
        """An isometric 3D Document as Draw makes it: Archicad's own isometric matrix, the faces back to front, and the
        overall sizes and the Front view's labels from the same layout Draw places (fdoc/iso.py).
        Returns (faces, layout, scale, text height)."""
        m = self.model
        pr = iso.Projection(m, iso.matrix(math.degrees(m.angle) + dict(CORNERS)[name]))
        front = self.drawn.get("Front") or next((self.drawn[v.name] for v in self.views if v.kind == "elevation" and v.name in self.drawn), None)
        labels = [(lab["part"], lab["text"]) for lab in front[1].labels] if front else []
        scale, th = (front[1].scale if front else 10), self.text_mm()
        key, kept = (id(m), tuple(labels), scale, th), self.__dict__.setdefault("_isos_kept", {})
        if kept.get(name, (None,))[0] != key:                 # the ray tests take a moment: only when something changed
            faces = []
            for k, part in enumerate(m.parts):
                for face in part["faces"]:
                    n, area = iso._normal(face[0])
                    if area < 1 or iso._dot(n, pr.eye) <= 1e-6:
                        continue
                    depth = sum(iso._dot(q, pr.eye) for q in face[0]) / len(face[0])
                    faces.append((depth, k, bridge([[pr(q) for q in lp] for lp in face]), n))
            faces.sort(key=lambda f: f[0])
            kept[name] = key, (faces, iso.layout(m, pr, labels, scale, th), scale, th)
        return kept[name][1]

    def _paint_iso(self):
        view = self._iso_view(self.tab)
        faces, lay, scale, _ = view
        x0, y0, x1, y1 = lay["window"]
        for _, _, poly, _ in faces:
            for x, y in poly:
                x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
        W, H, mg = self.cv.winfo_width(), self.cv.winfo_height(), 26 * self.k
        z = min((W - 2 * mg) / (x1 - x0), (H - 2 * mg) / (y1 - y0)) * self.zoom
        if z <= 0:
            return
        ox, oy = (W - z * (x1 - x0)) / 2 - z * x0 + self.pan[0], (H + z * (y1 - y0)) / 2 + z * y0 + self.pan[1]

        self._iso_art(self.cv, view, lambda p: (ox + p[0] * z, oy - p[1] * z), z * scale / 1000)
        note = f"  Hidden from this corner, no label: {', '.join(t.replace(chr(10), ' ') for t in lay['hidden'])}." if lay["hidden"] else ""
        self.hint.configure(text=f"{self.tab}, 1:{scale} on paper, an isometric 3D Document made with Dialog Surfer.{note}"
                            "  Scroll to zoom, drag to move, double-click to fit.")

    def _iso_art(self, cv, view, pt, paper_mm, tag=()):
        """pt maps the 3D Document's window (metres) to pixels, paper_mm = pixels per mm on paper."""
        (faces, lay, scale, th), m = view, self.model

        def shade(c, f):
            return "#" + "".join(f"{round(int(c[i:i + 2], 16) * f):02X}" for i in (1, 3, 5))
        for _, k, poly, n in faces:
            light = .78 + .22 * max(0.0, .3 * n[0] - .5 * n[1] + .8 * n[2])      # the top lightest, as Archicad shades
            cv.create_polygon([c for p in poly for c in pt(p)], fill=shade(tone(m.parts[k]["material"]), light),
                                   outline="#4A4A45", width=1, tags=tag)
        ink = C["text"]
        size = -max(1, round(th / .716 * paper_mm))
        for p, q, r, d, mm in lay["dims"]:
            L = (q[0] - p[0]) * d[0] + (q[1] - p[1]) * d[1]
            a, b = r, (r[0] + d[0] * L, r[1] + d[1] * L)
            for w, e in ((p, a), (q, b)):                    # witness lines
                cv.create_line(*pt(w), *pt(e), fill=ink, width=1, tags=tag)
            cv.create_line(*pt(a), *pt(b), fill=ink, width=1, tags=tag)
            t = .75 * scale / 1000
            for e in (a, b):                                  # 45 degree ticks
                cv.create_line(*pt((e[0] - t * (d[0] - d[1]), e[1] - t * (d[1] + d[0]))),
                                    *pt((e[0] + t * (d[0] - d[1]), e[1] + t * (d[1] + d[0]))), fill=ink, width=2, tags=tag)
            ang = math.degrees(math.atan2(d[1], d[0]))
            if ang > 90 or ang <= -90:
                ang -= 180 if ang > 90 else -180
            nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
            g = 1.6 * scale / 1000
            cv.create_text(*pt(((a[0] + b[0]) / 2 + nx * g, (a[1] + b[1]) / 2 + ny * g)), text=str(round(mm)),
                                fill=ink, font=(self.paper_font, size), angle=ang, tags=tag)
        for _, text, dot, mid, end in lay["labels"]:
            r = .5 * scale / 1000
            cv.create_oval(*pt((dot[0] - r, dot[1] + r)), *pt((dot[0] + r, dot[1] - r)), fill=ink, outline="", tags=tag)
            cv.create_line(*pt(dot), *pt(mid), *pt(end), fill=ink, width=1, tags=tag)
            rows = text.split("\n")
            for i, row in enumerate(rows):
                y = end[1] + ((len(rows) - 1) / 2 - i) * 1.6 * th * scale / 1000
                cv.create_text(*pt((end[0] + scale / 1000, y)), text=row, fill=ink, font=(self.paper_font, size), anchor="w", tags=tag)

    def _paint_top(self):
        v = View("Top", "plan")
        g = self.shown.get(v.key) or Shown(self.model, v)
        self.shown[v.key] = g
        W, H = self.cv.winfo_width(), self.cv.winfo_height()
        w, dp, _ = self.model.size
        pad = 105 * self.k
        z = min((W - 2 * pad) / w, (H - 2 * pad) / dp)
        if z <= 0:
            return
        ox, oy = (W - w * z) / 2, (H + dp * z) / 2
        self.top = (ox, oy, z)
        self._body(g, lambda x, y: (ox + x * z, oy - y * z), 2)
        self._symbols()

    def _symbols(self):
        """Everything on top of the furniture. Redrawn alone while a line is dragged."""
        cv, k, (ox, oy, z), (w, dp, _) = self.cv, self.k, self.top, self.model.size
        cv.delete("sym")
        for n, u in enumerate(self.views):
            if u.kind == "plan" or u.parent:
                continue
            if u.line:
                self._line_symbol(u, n)
                continue
            col = C["accent"] if u.on else C["faint"]
            tags = ("sym", f"v:{n}:side")                     # no spaces in tags: tkinter splits them there
            dx, dy = u.look[0], -u.look[1]                    # looking direction on the screen
            reach = (abs(dx) * w + abs(dy) * dp) * z / 2 + 44 * k
            cx, cy = ox + w * z / 2 - dx * reach, oy - dp * z / 2 - dy * reach
            ends = [(ox + x * z, oy - y * z) for q in self.views if q.line for x, y in q.line]
            for step in (0, 1, -1, 2, -2):                    # step aside when a section marker stands there
                sx, sy = cx + abs(dy) * step * 62 * k, cy + abs(dx) * step * 62 * k
                if all(abs(sx - x) > 62 * k or abs(sy - y) > 46 * k for x, y in ends):
                    cx, cy = sx, sy
                    break
            tip, wing = 15 * k, 11 * k
            cv.create_polygon(cx + dx * tip, cy + dy * tip, cx - dy * wing, cy + dx * wing, cx + dy * wing, cy - dx * wing,
                              fill=col if u.on else C["paper"], outline=col, width=2, tags=tags)
            cv.create_text(cx - dx * 34 * k, cy - dy * 16 * k, text=u.name, fill=col, font=self.f["bb" if u.on else "b"], tags=tags)
        if self.sketch and self.sketch["view"]:
            self._line_symbol(self.sketch["view"], None)
        self.hint.configure(text=(
            "Drag a line to move it, drag an end to turn it or to crop the view, double-click to look the other way.  Click an arrow to switch an elevation."
            if not self.sketch else "Move to the side it should look at, then click.  Esc cancels." if self.sketch["side"] else
            f"Draw the {self.sketch['kind']} line: press and drag, or click two points.  Shift keeps 45\u00b0 steps.  Esc cancels."))

    def _line_symbol(self, u, n):
        """The line, and at both ends a marker whose arrow points where the view looks."""
        cv, k, (ox, oy, z) = self.cv, self.k, self.top
        new, picked = n is None, u is self.picked
        col = C["accent"] if u.on else C["faint"]
        ends = [(ox + x * z, oy - y * z) for x, y in u.line]
        lx, ly = u.look[0], -u.look[1]
        tag = (lambda part: ("sym",)) if new else (lambda part: ("sym", f"v:{n}:{part}"))              # noqa: E731
        cv.create_line(*ends[0], *ends[1], fill=col, width=3 if picked or new else 2, tags=tag("line"),
                       **({"dash": (14, 4, 3, 4)} if u.kind == "section" else {}))
        L = math.dist(*ends) or 1
        ex, ey = (ends[1][0] - ends[0][0]) / L, (ends[1][1] - ends[0][1]) / L
        r, t = 11 * k, u.name.split()[-1]
        for i, (px, py) in enumerate(ends):
            s = -1 if i == 0 else 1                           # the marker stands beyond the node
            cx, cy = px + s * ex * (r + 5 * k), py + s * ey * (r + 5 * k)
            if not new or self.sketch["side"]:
                cv.create_polygon(cx + lx * 24 * k, cy + ly * 24 * k, cx + ex * r * 1.25, cy + ey * r * 1.25,
                                  cx - ex * r * 1.25, cy - ey * r * 1.25, fill=col, outline="", tags=tag("line"))
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=C["paper"], outline=col, width=2, tags=tag("line"))
            cv.create_text(cx, cy, text=t, fill=col, font=self.f["bb"], tags=tag("line"))
            q = (5 if picked else 4) * k
            cv.create_rectangle(px - q, py - q, px + q, py + q, fill=col if picked else C["paper"], outline=col, width=2, tags=tag(f"n{i}"))

    # ---- mouse on the top view --------------------------------------------------------------------------------
    def _mm(self, e):
        ox, oy, z = self.top
        return (e.x - ox) / z, (oy - e.y) / z

    def _straight(self, a, b, e):
        """Near the furniture's own directions a line snaps to them; with Shift it keeps 45 degree steps."""
        ang, L = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), math.dist(a, b)
        step = 45 if e.state & 1 else 90
        near = round(ang / step) * step
        if abs(ang - near) > 3 and step == 90:
            return b
        c, s = round(math.cos(math.radians(near)), 9), round(math.sin(math.radians(near)), 9)
        along = (b[0] - a[0]) * c + (b[1] - a[1]) * s
        return a[0] + c * along, a[1] + s * along

    def _hit(self, e):
        """(view, what was hit): nodes win over lines."""
        best = None
        for item in reversed(self.cv.find_overlapping(e.x - 5, e.y - 5, e.x + 5, e.y + 5)):
            for t in self.cv.gettags(item):
                if t.startswith("v:"):
                    _, n, part = t.split(":")
                    if part[0] == "n":
                        return self.views[int(n)], part
                    best = best or (self.views[int(n)], part)
        return best

    def _zoom(self, e):
        if self.model and (self.tab in self.drawn or self.tab in dict(CORNERS)):
            old, self.zoom = self.zoom, min(max(self.zoom * 1.2 ** (e.delta / 120), 1.0), 8.0)
            f, cx, cy = self.zoom / old, e.x - self.cv.winfo_width() / 2, e.y - self.cv.winfo_height() / 2
            self.pan = (cx - (cx - self.pan[0]) * f, cy - (cy - self.pan[1]) * f) if self.zoom > 1 else (0.0, 0.0)
            self.paint()

    def _fit(self, _=None):
        if self.model and (self.tab in self.drawn or self.tab in dict(CORNERS)):
            self.zoom, self.pan = 1.0, (0.0, 0.0)
            self.paint()

    def _hover(self, e):
        if self.sketch and self.sketch["kind"] == "detail":
            self.cv.configure(cursor="crosshair")
        elif self.sketch and self.tab not in self.drawn:
            self.cv.configure(cursor="crosshair")
            self._sketch_to(e)
        elif self.model and self.tab not in self.drawn:
            h = self._hit(e)
            self.cv.configure(cursor="" if not h else "hand2" if h[1] == "side" else "fleur" if h[1] == "line" else "crosshair")
        else:
            self.cv.configure(cursor="")

    def _sketch_to(self, e):
        k, p = self.sketch, self._mm(e)
        if k["side"]:
            a, b = k["view"].line
            left = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0
            k["view"].set_line(a, b, 1 if left else -1)
        elif k["a"]:
            b = self._straight(k["a"], p, e)
            if math.dist(k["a"], b) * self.top[2] > 8:
                names = (f"Section {c}" for c in "CDEFGHIJKLMNOPQRSTUVWXYZ") if k["kind"] == "section" else (f"Elevation {i}" for i in range(1, 99))
                k["view"] = View.by_line(self._free(names), k["kind"], k["a"], b)
            else:
                k["view"] = None
        self._symbols()

    def _press(self, e):
        self.cv.focus_set()
        self.grab = self.drag = None
        if not self.model:
            return
        if self.sketch and self.sketch["kind"] == "detail":
            self.sketch["a"] = self._on_view(e)
            self.sketch["at"] = e.x, e.y
        elif self.tab in self.drawn or self.tab in dict(CORNERS):
            self.grab = (e.x - self.pan[0], e.y - self.pan[1])
        elif self.sketch:
            if self.sketch["side"]:
                v, self.sketch = self.sketch["view"], None
                self.views.append(v)
                self.picked = v
                self._view_rows()
                self.refresh()
            elif not self.sketch["a"]:
                self.sketch["a"] = self._mm(e)
        else:
            h = self._hit(e)
            self.picked = h[0] if h and h[0].line else None
            if h:
                self.drag = (*h, self._mm(e), h[0].line and list(h[0].line))
            self._symbols()

    def _move(self, e):
        if self.grab:
            self.pan = (e.x - self.grab[0], e.y - self.grab[1])
            self.paint()
        elif self.sketch and self.sketch["kind"] == "detail":
            if self.sketch["a"]:
                self.cv.delete("sketch")
                self.cv.create_rectangle(*self.sketch["at"], e.x, e.y, outline=C["accent"], width=2, dash=(6, 4), tags="sketch")
        elif self.sketch:
            self._sketch_to(e)
        elif self.drag and self.drag[0].line:
            v, part, at, line = self.drag
            p = self._mm(e)
            if part == "line":
                v.set_line(*((q[0] + p[0] - at[0], q[1] + p[1] - at[1]) for q in line))
            else:
                i = int(part[1])
                fixed = line[1 - i]
                q = self._straight(fixed, p, e)
                if math.dist(fixed, q) * self.top[2] > 20:
                    v.set_line(*((q, fixed) if i == 0 else (fixed, q)))
            v.note.configure(text=self._cut_note(v))
            self._symbols()

    def _drop(self, e):
        drag, self.drag, self.grab = self.drag, None, None
        if self.sketch and self.sketch["kind"] == "detail":
            if self.sketch["a"]:
                self._detail_done(e)
        elif self.sketch:
            if self.sketch["view"] and not self.sketch["side"]:
                self.sketch["side"] = True
                self._sketch_to(e)
        elif drag and drag[1] == "side":
            h = self._hit(e)
            if h and h[0] is drag[0]:
                h[0].on = not h[0].on
                self._view_rows()
                self.refresh()
        elif drag and drag[0].line != drag[3]:
            self.refresh()

    def _double(self, e):
        if self.model and (self.tab in self.drawn or self.tab in dict(CORNERS)):
            self._fit()
        elif self.sketch:
            self._press(e)
        elif self.model:
            h = self._hit(e)
            if h and h[0].line:
                self.flip(h[0])


def run(port=None, sample=None, ready=None, hidden=False):
    try:                                                      # sharp text on scaled Windows screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (ImportError, AttributeError, OSError):
        pass
    root = tk.Tk()
    if hidden:
        root.withdraw()
    app = App(root, port)
    if sample:
        root.after(200, lambda: app.load(*read.load_sample(sample), f"Sample {sample}"))
    if ready:
        root.after(2500, lambda: ready(app))
    root.mainloop()
