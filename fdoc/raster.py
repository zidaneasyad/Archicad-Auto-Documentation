"""A drawing as one smooth picture. `sheet(w, h)` gives something that takes the same create_line, create_polygon, create_text ...
calls as a tkinter Canvas, but paints them with edge smoothing into a bitmap (GDI+, part of Windows, nothing to install).
The layout window then moves one picture instead of thousands of canvas lines. None where GDI+ is missing (macOS): the caller
draws on the canvas itself, which is already smooth there."""
from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from ctypes import byref, c_float, c_int, c_uint, c_void_p

_gdi = None
ANCHOR = {"n": (1, 0), "s": (1, 2), "w": (0, 1), "e": (2, 1), "center": (1, 1), "nw": (0, 0), "ne": (2, 0), "sw": (0, 2), "se": (2, 2)}


def _start():
    global _gdi
    if _gdi is None:
        _gdi = False
        if sys.platform == "win32":
            class Startup(ctypes.Structure):
                _fields_ = [("version", c_uint), ("debug", c_void_p), ("no_thread", c_int), ("no_codecs", c_int)]
            try:
                g, token = ctypes.WinDLL("gdiplus"), ctypes.c_size_t()
                if g.GdiplusStartup(byref(token), byref(Startup(1, None, 0, 0)), None) == 0:
                    _gdi = g
            except (OSError, AttributeError):
                pass
    return _gdi


def sheet(w, h, paper="#FFFFFF"):
    g = _start()
    return Sheet(g, max(int(w), 1), max(int(h), 1), paper) if g else None


def _argb(c):
    return c_uint(0xFF000000 | int(c[1:7], 16))


class Sheet:
    def __init__(self, g, w, h, paper):
        self.g, self.w, self.h, self.stride = g, w, h, (w * 3 + 3) // 4 * 4
        self.buf, self.bmp, self.gr, self.fonts = ctypes.create_string_buffer(self.stride * h), c_void_p(), c_void_p(), {}
        g.GdipCreateBitmapFromScan0(w, h, self.stride, 0x21808, self.buf, byref(self.bmp))      # 24 bit colour
        if g.GdipGetImageGraphicsContext(self.bmp, byref(self.gr)):
            raise OSError("GDI+ could not make the picture")
        g.GdipSetSmoothingMode(self.gr, 4)                    # smooth edges
        g.GdipSetTextRenderingHint(self.gr, 4)
        g.GdipGraphicsClear(self.gr, _argb(paper))

    def _pen(self, fill, width, dash, square=False):
        p = c_void_p()
        self.g.GdipCreatePen1(_argb(fill), c_float(max(width, 1)), 2, byref(p))
        if dash:
            self.g.GdipSetPenDashArray(p, (c_float * len(dash))(*(d / max(width, 1) for d in dash)), len(dash))
        if square:
            self.g.GdipSetPenLineCap197819(p, 1, 1, 0)
        return p

    def _brush(self, fill):
        b = c_void_p()
        self.g.GdipCreateSolidFill(_argb(fill), byref(b))
        return b

    def create_line(self, *c, fill="#000000", width=1, dash=None, capstyle="", tags=None):
        p = self._pen(fill, width, dash, capstyle == "projecting")
        self.g.GdipDrawLines(self.gr, p, (c_float * len(c))(*c), len(c) // 2)
        self.g.GdipDeletePen(p)

    def create_polygon(self, *c, fill="", outline="", width=1, tags=None):
        c = c[0] if len(c) == 1 else c
        pts = (c_float * len(c))(*c)
        if fill:
            b = self._brush(fill)
            self.g.GdipFillPolygon(self.gr, b, pts, len(c) // 2, 0)
            self.g.GdipDeleteBrush(b)
        if outline:
            p = self._pen(outline, width, None)
            self.g.GdipDrawPolygon(self.gr, p, pts, len(c) // 2)
            self.g.GdipDeletePen(p)

    def _shape(self, name, c, fill, outline, width, dash):
        x, y, r, t = min(c[0], c[2]), min(c[1], c[3]), abs(c[2] - c[0]), abs(c[3] - c[1])
        box = [c_float(v) for v in (x, y, r, t)]
        if fill:
            b = self._brush(fill)
            getattr(self.g, "GdipFill" + name)(self.gr, b, *box)
            self.g.GdipDeleteBrush(b)
        if outline:
            p = self._pen(outline, width, dash)
            getattr(self.g, "GdipDraw" + name)(self.gr, p, *box)
            self.g.GdipDeletePen(p)

    def create_rectangle(self, *c, fill="", outline="#000000", width=1, dash=None, tags=None):
        self._shape("Rectangle", c, fill, outline, width, dash)

    def create_oval(self, *c, fill="", outline="#000000", width=1, dash=None, tags=None):
        self._shape("Ellipse", c, fill, outline, width, dash)

    def _font(self, font):
        if font not in self.fonts:
            fam, f = c_void_p(), c_void_p()
            if self.g.GdipCreateFontFamilyFromName(ctypes.c_wchar_p(font[0]), None, byref(fam)):
                self.g.GdipGetGenericFontFamilySansSerif(byref(fam))
            self.g.GdipCreateFont(fam, c_float(abs(font[1])), int("bold" in font[2:]), 2, byref(f))          # size in pixels
            self.g.GdipDeleteFontFamily(fam)
            self.fonts[font] = f
        return self.fonts[font]

    def create_text(self, x, y, text="", fill="#000000", font=("Arial", -10), anchor="center", angle=0, justify=None, tags=None):
        g, form, b = self.g, c_void_p(), self._brush(fill)
        g.GdipCreateStringFormat(0x5000, 0, byref(form))      # never wrapped, never cut
        g.GdipSetStringFormatAlign(form, ANCHOR[anchor][0])
        g.GdipSetStringFormatLineAlign(form, ANCHOR[anchor][1])
        g.GdipTranslateWorldTransform(self.gr, c_float(x), c_float(y), 0)
        g.GdipRotateWorldTransform(self.gr, c_float(-angle), 0)
        g.GdipDrawString(self.gr, ctypes.c_wchar_p(text), -1, self._font(tuple(font)), byref((c_float * 4)()), form, b)
        g.GdipResetWorldTransform(self.gr)
        g.GdipDeleteStringFormat(form)
        g.GdipDeleteBrush(b)

    def image(self, master):
        """The finished picture for a Canvas. The sheet is spent after it."""
        g = self.g
        g.GdipFlush(self.gr, 1)
        for f in self.fonts.values():
            g.GdipDeleteFont(f)
        g.GdipDeleteGraphics(self.gr)
        g.GdipDisposeImage(self.bmp)
        row, raw = self.w * 3, self.buf.raw
        if row != self.stride:
            raw = b"".join(raw[i * self.stride:i * self.stride + row] for i in range(self.h))
        rgb = bytearray(row * self.h)
        rgb[0::3], rgb[1::3], rgb[2::3] = raw[2:row * self.h:3], raw[1:row * self.h:3], raw[0:row * self.h:3]
        return tk.PhotoImage(master=master, data=b"P6 %d %d 255\n" % (self.w, self.h) + bytes(rgb), format="ppm")
