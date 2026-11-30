"""Small drawing kit for the architecture figures (textbook block-diagram style).

I keep the primitives here and the figures in arch_diagrams.py. Everything is
drawn in "units" of 0.1 inch, so a figure 65 units wide prints 6.5 inches wide
and a 7 pt label is about one unit tall. I size every figure for the page it
goes on, which keeps the lettering the same size in every figure.

Conventions, the ones digital design textbooks use:
  - data wires are black, control wires blue; an arrowhead shows direction
  - a slash with a number across a wire gives its width in bits
  - registers are gray with a clock triangle; pipeline registers are tall bars
  - memories are light gray, combinational logic white, off-chip parts dashed
  - a small half-circle "hop" marks two wires that cross without connecting
"""

from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Circle, FancyArrowPatch, Polygon, Rectangle  # noqa: E402

plt.rcParams.update(
    {
        "font.family": ["Arial", "DejaVu Sans"],
        "font.size": 7,
        "pdf.fonttype": 42,
        "svg.fonttype": "none",
        "mathtext.fontset": "custom",
        "mathtext.rm": "Arial",
        "mathtext.it": "Arial:italic",
    }
)

U = 0.1  # inches per unit
INK = "#161616"
CTRL = "#2457a6"  # control signals
MUTED = "#6b6b6b"
MEM = "#e4e4e4"  # memories and buffers
REG = "#c4c4c4"  # registers
SHADE = "#f2f2f2"  # light background for grouped regions
HI = "#ffe08a"  # highlight in the locator map
WHITE = "#ffffff"
MONO = ["Consolas", "DejaVu Sans Mono"]

LW = 0.8  # line width of wires and outlines (points)
FS = 6.6  # normal label size
FS_S = 5.6  # small label size
FS_T = 7.4  # region title size

AL, AW = 0.85, 0.30  # arrowhead length and half width
HB = 6.2  # height of the header band added above every figure


class Box:
    """A rectangle I can hang wires on: edge points by fraction along an edge."""

    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    def L(self, f=0.5):
        return (self.x, self.y + f * self.h)

    def R(self, f=0.5):
        return (self.x + self.w, self.y + f * self.h)

    def T(self, f=0.5):
        return (self.x + f * self.w, self.y + self.h)

    def B(self, f=0.5):
        return (self.x + f * self.w, self.y)

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    @property
    def x2(self):
        return self.x + self.w

    @property
    def y2(self):
        return self.y + self.h


class Diagram:
    """One figure. Body coordinates run from (0, 0) to (w, h); the header band
    with the breadcrumb and the locator map sits above that, at y = h .. h+HB."""

    def __init__(self, w, h, crumb=None, hl=None, header=True, ybot=1.2):
        self.w, self.h = w, h
        self.H = h + (HB if header else 0)
        self.fig = plt.figure(figsize=(w * U, (self.H + ybot) * U))
        ax = self.fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, w)
        ax.set_ylim(-ybot, self.H)
        ax.set_aspect("equal")
        ax.axis("off")
        self.ax = ax
        self._movable = []  # (text, x, y, candidate offsets) placed by autoplace()
        if header:
            self._header(crumb or "", hl or set())

    # ---- text ------------------------------------------------------------
    def t(
        self,
        x,
        y,
        s,
        size=FS,
        ha="center",
        va="center",
        color=INK,
        weight="normal",
        style="normal",
        rot=0,
        z=6,
        family=None,
        bg=None,
        auto=None,
    ):
        """Draw a label. auto lists (dx, dy) offsets to try when the label at (x, y)
        would touch a line or another label; autoplace() picks the first clear one."""
        kw = {}
        if family:
            kw["family"] = family
        if bg:
            kw["bbox"] = dict(boxstyle="square,pad=0.08", fc=bg, ec="none")
        art = self.ax.text(
            x,
            y,
            s,
            fontsize=size,
            ha=ha,
            va=va,
            color=color,
            weight=weight,
            style=style,
            rotation=rot,
            zorder=z,
            linespacing=1.18,
            **kw,
        )
        if auto:
            self._movable.append((art, x, y, list(auto)))
        return art

    def mono(self, x, y, s, size=FS_S, **kw):
        self.t(x, y, s, size=size, family=MONO, **kw)

    # ---- blocks ------------------------------------------------------------
    def box(
        self,
        x,
        y,
        w,
        h,
        s=None,
        sub=None,
        fill=WHITE,
        lw=LW,
        ls="-",
        size=FS,
        weight="bold",
        subsize=FS_S,
        color=INK,
        z=2,
        sub_gap=None,
        ec=None,
        title_y=None,
    ):
        self.ax.add_patch(
            Rectangle((x, y), w, h, fc=fill, ec=ec or color, lw=lw, ls=ls, zorder=z, joinstyle="miter", gid="box")
        )
        if s and sub:
            # Title and sub-text as one block, centred in the box.
            n = len(sub.splitlines())
            line = subsize * 1.18 / 72 / U
            head = size * 1.2 / 72 / U
            block = head + 0.3 + n * line
            top = (title_y + head / 2) if title_y is not None else (y + h / 2 + block / 2)
            self.t(x + w / 2, top - head / 2, s, size=size, weight=weight, color=color, z=z + 4)
            self.t(x + w / 2, top - head - 0.3 - (sub_gap or 0), sub, size=subsize, color=color, z=z + 4, va="top")
        elif s:
            self.t(x + w / 2, y + h / 2, s, size=size, weight=weight, color=color, z=z + 4)
        return Box(x, y, w, h)

    def logic(self, x, y, w, h, s, size=FS_S, weight="normal", **kw):
        """A plain combinational block with a regular-weight label."""
        return self.box(x, y, w, h, s, size=size, weight=weight, **kw)

    def mem(self, x, y, w, h, s=None, sub=None, **kw):
        kw.setdefault("fill", MEM)
        return self.box(x, y, w, h, s, sub, **kw)

    def reg(self, x, y, w, h, s=None, size=FS_S, weight="normal", clock=True, **kw):
        kw.setdefault("fill", REG)
        b = self.box(x, y, w, h, s, size=size, weight=weight, **kw)
        if clock:
            self.clock_tri(x + w / 2, y, min(0.9, w * 0.5))
        return b

    def clock_tri(self, x, y, base=0.9, up=True):
        hgt = base * 0.62 * (1 if up else -1)
        self.ax.add_patch(
            Polygon(
                [(x - base / 2, y), (x + base / 2, y), (x, y + hgt)], closed=True, fc="none", ec=INK, lw=0.6, zorder=7
            )
        )

    def pipereg(self, x, y0, y1, label=None, w=0.8, size=FS_S, color=INK, lab_y=None):
        self.ax.add_patch(Rectangle((x - w / 2, y0), w, y1 - y0, fc=REG, ec=INK, lw=0.7, zorder=4))
        self.clock_tri(x, y0, w * 0.9)
        if label:
            self.t(x, (lab_y if lab_y is not None else y1 + 0.9), label, size=size, color=color, weight="bold")
        return Box(x - w / 2, y0, w, y1 - y0)

    def region(
        self,
        x,
        y,
        w,
        h,
        label=None,
        ls=(0, (4, 2)),
        lw=0.7,
        fill=None,
        size=FS_T,
        weight="bold",
        loc="tl",
        color=INK,
        z=0,
        sub=None,
    ):
        self.ax.add_patch(Rectangle((x, y), w, h, fc=fill or "none", ec=color, lw=lw, ls=ls, zorder=z))
        if label:
            if loc == "tl":
                self.t(x + 0.7, y + h - 0.95, label, size=size, ha="left", weight=weight, color=color, z=z + 5)
                if sub:
                    self.t(x + 0.7, y + h - 2.05, sub, size=FS_S, ha="left", color=MUTED, z=z + 5, va="center")
            elif loc == "tr":
                self.t(x + w - 0.7, y + h - 0.95, label, size=size, ha="right", weight=weight, color=color, z=z + 5)
            elif loc == "bl":
                self.t(x + 0.7, y + 0.95, label, size=size, ha="left", weight=weight, color=color, z=z + 5)
        return Box(x, y, w, h)

    def mux(self, x, y, w, h, labels=("0", "1"), flip=False, sel=None, sel_side="b", size=FS_S - 0.4, fill=WHITE):
        """A trapezoid mux. Inputs on the wide edge, output in the middle of the
        narrow edge. Returns (inputs, output, select point)."""
        k = 0.22 * h
        if not flip:
            pts = [(x, y), (x + w, y + k), (x + w, y + h - k), (x, y + h)]
            ins = [(x, y + h * (i + 1) / (len(labels) + 1)) for i in range(len(labels))][::-1]
            out = (x + w, y + h / 2)
        else:
            pts = [(x, y + k), (x + w, y), (x + w, y + h), (x, y + h - k)]
            ins = [(x + w, y + h * (i + 1) / (len(labels) + 1)) for i in range(len(labels))][::-1]
            out = (x, y + h / 2)
        self.ax.add_patch(Polygon(pts, closed=True, fc=fill, ec=INK, lw=LW, zorder=3))
        for (px, py), lab in zip(ins, labels, strict=True):
            dx = 0.55 if not flip else -0.55
            self.t(px + dx, py, lab, size=size, z=8)
        selp = (x + w / 2, y + k / 2) if sel_side == "b" else (x + w / 2, y + h - k / 2)
        if sel:
            sy = selp[1] - 1.6 if sel_side == "b" else selp[1] + 1.6
            self.wire([(selp[0], sy), selp], color=CTRL)
            self.t(
                selp[0],
                sy - 0.55 if sel_side == "b" else sy + 0.55,
                sel,
                size=FS_S - 0.3,
                color=CTRL,
                va="top" if sel_side == "b" else "bottom",
            )
        return ins, out, selp

    def op(self, x, y, sym, r=1.0, size=FS + 1.5):
        """An arithmetic operator drawn as a circle (adder, multiplier ...)."""
        self.ax.add_patch(Circle((x, y), r, fc=WHITE, ec=INK, lw=LW, zorder=3))
        self.t(x, y + 0.05, sym, size=size, z=8)
        return Box(x - r, y - r, 2 * r, 2 * r)

    def alu(self, x, y, w, h, s="", size=FS_S):
        """The notched adder/ALU shape used in textbook datapaths (inputs on the left)."""
        n = h * 0.18
        pts = [
            (x, y),
            (x + w, y + h * 0.28),
            (x + w, y + h * 0.72),
            (x, y + h),
            (x, y + h / 2 + n),
            (x + w * 0.28, y + h / 2),
            (x, y + h / 2 - n),
        ]
        self.ax.add_patch(Polygon(pts, closed=True, fc=WHITE, ec=INK, lw=LW, zorder=3))
        if s:
            self.t(x + w * 0.62, y + h / 2, s, size=size, z=8)
        ins = [(x, y + h * 0.78), (x, y + h * 0.22)]
        return ins, (x + w, y + h / 2)

    # ---- wires -------------------------------------------------------------
    def wire(
        self,
        pts,
        color=INK,
        lw=LW,
        arrow=True,
        start=False,
        ls="-",
        z=3,
        bus=None,
        bus_seg=0,
        bus_t=0.5,
        hops=(),
        dots=(),
        head=None,
    ):
        """An orthogonal polyline. hops lists points on horizontal segments where
        this wire jumps over another one."""
        pts = [tuple(p) for p in pts]
        al = head or AL
        draw = list(pts)
        if arrow and len(pts) >= 2:
            draw[-1] = self._pullback(pts[-2], pts[-1], al * 0.85)
        if start and len(pts) >= 2:
            draw[0] = self._pullback(pts[1], pts[0], al * 0.85)
        # split horizontal segments at hops
        xs, ys = [], []
        for i in range(len(draw) - 1):
            (x0, y0), (x1, y1) = draw[i], draw[i + 1]
            seg_hops = []
            if abs(y0 - y1) < 1e-9:
                for hx, hy in hops:
                    if abs(hy - y0) < 0.05 and min(x0, x1) < hx < max(x0, x1):
                        seg_hops.append(hx)
            if not xs:
                xs.append(x0)
                ys.append(y0)
            if seg_hops:
                seg_hops.sort(reverse=x1 < x0)
                sgn = 1 if x1 > x0 else -1
                for hx in seg_hops:
                    r = 0.45
                    xs.append(hx - sgn * r)
                    ys.append(y0)
                    for k in range(1, 12):
                        a = math.pi * k / 12
                        xs.append(hx - sgn * r * math.cos(a))
                        ys.append(y0 + r * math.sin(a))
                    xs.append(hx + sgn * r)
                    ys.append(y0)
            xs.append(x1)
            ys.append(y1)
        self.ax.plot(
            xs,
            ys,
            color=color,
            lw=lw,
            ls=ls,
            zorder=z,
            solid_joinstyle="miter",
            solid_capstyle="butt",
            dash_capstyle="butt",
        )
        if arrow and len(pts) >= 2:
            self.arrowhead(pts[-2], pts[-1], color, al)
        if start and len(pts) >= 2:
            self.arrowhead(pts[1], pts[0], color, al)
        if bus is not None:
            (x0, y0), (x1, y1) = pts[bus_seg], pts[bus_seg + 1]
            self.busmark(x0 + (x1 - x0) * bus_t, y0 + (y1 - y0) * bus_t, bus, horiz=abs(y1 - y0) < 1e-9, color=color)
        for d in dots:
            self.dot(*d, color=color)

    def cwire(self, pts, **kw):
        kw.setdefault("color", CTRL)
        kw.setdefault("lw", 0.7)
        self.wire(pts, **kw)

    @staticmethod
    def _pullback(p0, p1, d):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        n = math.hypot(dx, dy) or 1.0
        return (p1[0] - dx / n * d, p1[1] - dy / n * d)

    def arrowhead(self, p0, p1, color=INK, al=AL):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        n = math.hypot(dx, dy) or 1.0
        ux, uy = dx / n, dy / n
        aw = AW * al / AL
        bx, by = p1[0] - ux * al, p1[1] - uy * al
        pts = [p1, (bx - uy * aw, by + ux * aw), (bx + uy * aw, by - ux * aw)]
        self.ax.add_patch(Polygon(pts, closed=True, fc=color, ec=color, lw=0.3, zorder=7))

    def busmark(self, x, y, n, horiz=True, color=INK, side=1):
        s = 0.5
        if horiz:
            self.ax.plot([x - s * 0.55, x + s * 0.55], [y - s, y + s], color=color, lw=0.6, zorder=6)
            self.t(x + 0.15, y + s + 0.55 * side, str(n), size=FS_S - 0.6, color=color, z=8)
        else:
            self.ax.plot([x - s, x + s], [y - s * 0.55, y + s * 0.55], color=color, lw=0.6, zorder=6)
            self.t(x + s + 0.35, y + 0.05, str(n), size=FS_S - 0.6, color=color, ha="left", z=8)

    def dot(self, x, y, color=INK, r=0.24):
        self.ax.add_patch(Circle((x, y), r, fc=color, ec=color, lw=0.3, zorder=8))

    def wlabel(self, x, y, s, size=FS_S, color=INK, ha="center", va="bottom", **kw):
        """A wire label, sitting just above (va=bottom) or beside a wire."""
        dy = 0.25 if va == "bottom" else (-0.25 if va == "top" else 0)
        self.t(x, y + dy, s, size=size, color=color, ha=ha, va=va, **kw)

    # ---- state machines ----------------------------------------------------
    def state(self, x, y, name, r=2.3, sub=None, fill=WHITE, size=FS_S + 0.4, start=False):
        self.ax.add_patch(Circle((x, y), r, fc=fill, ec=INK, lw=LW, zorder=3))
        if sub:
            self.t(x, y + 0.45, name, size=size, weight="bold", z=8)
            self.t(x, y - 0.75, sub, size=FS_S - 0.6, color=MUTED, z=8)
        else:
            self.t(x, y, name, size=size, weight="bold", z=8)
        if start:
            self.ax.add_patch(Circle((x, y), r + 0.4, fc="none", ec=INK, lw=0.6, zorder=3))
        return (x, y, r)

    def trans(
        self,
        a,
        b,
        label=None,
        rad=0.0,
        lpos=0.5,
        loff=(0, 0),
        color=INK,
        size=FS_S - 0.3,
        la=None,
        lb=None,
        ha="center",
        lcolor=None,
        lxy=None,
    ):
        """A transition arrow between two states (x, y, r). la/lb pick the angle
        (degrees) where it leaves a and enters b; by default the center line."""
        ax0, ay0, ar = a
        bx0, by0, br = b
        ang = math.atan2(by0 - ay0, bx0 - ax0)
        a_ang = math.radians(la) if la is not None else ang
        b_ang = math.radians(lb) if lb is not None else ang + math.pi
        p0 = (ax0 + ar * math.cos(a_ang), ay0 + ar * math.sin(a_ang))
        p1 = (bx0 + br * math.cos(b_ang), by0 + br * math.sin(b_ang))
        arr = FancyArrowPatch(
            p0,
            p1,
            connectionstyle=f"arc3,rad={rad}",
            arrowstyle="-|>",
            mutation_scale=6.5,
            lw=0.7,
            color=color,
            zorder=4,
            shrinkA=0,
            shrinkB=0,
        )
        self.ax.add_patch(arr)
        if label:
            mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
            dx, dy = p1[0] - p0[0], p1[1] - p0[1]
            n = math.hypot(dx, dy) or 1.0
            # midpoint of the arc3 curve, then candidate spots along its normal
            cx, cy = mx + rad * dy * 0.5, my - rad * dx * 0.5
            if rad == 0:
                cx, cy = p0[0] + dx * lpos, p0[1] + dy * lpos
            nx, ny = -dy / n, dx / n
            cand = []
            for k in (1.0, 1.6, 2.3, 3.1, 4.0):
                for sgn in (1, -1):
                    for a in (0.0, 0.18, -0.18):
                        cand.append((sgn * nx * k + dx * a, sgn * ny * k + dy * a))
            if lxy is not None:
                cx, cy = lxy
                cand = [(0, 0.6), (0, -0.6), (0, 1.2), (0, -1.2)]
            self.t(cx + loff[0], cy + loff[1], label, size=size, color=lcolor or color, ha=ha, z=9, auto=cand)

    def loop(self, s, label=None, ang=90, color=INK, size=FS_S - 0.3, loff=(0, 0), ha="center"):
        """A self-loop on state s, drawn outside the circle at angle ang (degrees)."""
        x, y, r = s
        a0, a1 = math.radians(ang - 28), math.radians(ang + 28)
        p0 = (x + r * math.cos(a0), y + r * math.sin(a0))
        p1 = (x + r * math.cos(a1), y + r * math.sin(a1))
        arr = FancyArrowPatch(
            p0,
            p1,
            connectionstyle="arc3,rad=1.9",
            arrowstyle="-|>",
            mutation_scale=6,
            lw=0.7,
            color=color,
            zorder=4,
            shrinkA=0,
            shrinkB=0,
        )
        self.ax.add_patch(arr)
        if label:
            ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            d = r + 2.4
            cand = [(ca * k, sa * k) for k in (0.6, 1.2, 1.9, 2.7, 3.6)]
            self.t(x + d * ca + loff[0], y + d * sa + loff[1], label, size=size, color=color, ha=ha, z=9, auto=cand)

    # ---- waveforms -----------------------------------------------------------
    def clock_wave(self, x0, y, period, n, hgt=1.4, label="clk", color=INK):
        xs, ys = [x0], [y]
        for i in range(n):
            xa = x0 + i * period
            xs += [xa, xa, xa + period / 2, xa + period / 2, xa + period]
            ys += [y, y + hgt, y + hgt, y, y]
        self.ax.plot(xs, ys, color=color, lw=0.7, zorder=4)
        self.t(x0 - 0.8, y + hgt / 2, label, ha="right", size=FS_S, family=MONO)

    def bit_wave(self, x0, y, period, levels, hgt=1.4, label="", color=INK):
        xs, ys = [], []
        for i, v in enumerate(levels):
            xa = x0 + i * period
            yy = y + (hgt if v else 0)
            xs += [xa, xa + period]
            ys += [yy, yy]
        self.ax.plot(xs, ys, color=color, lw=0.8, zorder=4, drawstyle="default")
        # vertical edges
        for i in range(1, len(levels)):
            if levels[i] != levels[i - 1]:
                xa = x0 + i * period
                self.ax.plot([xa, xa], [y, y + hgt], color=color, lw=0.8, zorder=4)
        self.t(x0 - 0.8, y + hgt / 2, label, ha="right", size=FS_S, family=MONO)

    def bus_wave(self, x0, y, period, values, hgt=1.4, label="", color=INK, size=FS_S - 0.5):
        """values: list of strings per clock, None for don't-care; equal neighbours merge."""
        segs = []
        for i, v in enumerate(values):
            if segs and segs[-1][2] == v:
                segs[-1][1] = i + 1
            else:
                segs.append([i, i + 1, v])
        e = 0.35
        for a, b, v in segs:
            xa, xb = x0 + a * period, x0 + b * period
            if v is None:
                self.ax.add_patch(
                    Polygon(
                        [
                            (xa + e, y),
                            (xb - e, y),
                            (xb, y + hgt / 2),
                            (xb - e, y + hgt),
                            (xa + e, y + hgt),
                            (xa, y + hgt / 2),
                        ],
                        closed=True,
                        fc="#dcdcdc",
                        ec=color,
                        lw=0.6,
                        zorder=4,
                        hatch="////",
                    )
                )
            else:
                self.ax.add_patch(
                    Polygon(
                        [
                            (xa + e, y),
                            (xb - e, y),
                            (xb, y + hgt / 2),
                            (xb - e, y + hgt),
                            (xa + e, y + hgt),
                            (xa, y + hgt / 2),
                        ],
                        closed=True,
                        fc=WHITE,
                        ec=color,
                        lw=0.6,
                        zorder=4,
                    )
                )
                self.t((xa + xb) / 2, y + hgt / 2, v, size=size, z=8, family=MONO)
        self.t(x0 - 0.8, y + hgt / 2, label, ha="right", size=FS_S, family=MONO)

    # ---- bit fields ----------------------------------------------------------
    def fields(self, x, y, total_w, h, fields, msb=None, size=FS_S, top_labels=True, fill=WHITE):
        """fields: list of (label, width_units, bit_range_text or None, fill or None)."""
        cx = x
        for lab, wu, rng, fl in fields:
            self.ax.add_patch(Rectangle((cx, y), wu, h, fc=fl or fill, ec=INK, lw=LW, zorder=3))
            self.t(cx + wu / 2, y + h / 2, lab, size=size, z=8)
            if rng and top_labels:
                self.t(cx + wu / 2, y + h + 0.55, rng, size=FS_S - 0.7, color=MUTED, z=8, family=MONO)
            cx += wu
        return cx

    # ---- header: breadcrumb + locator map ------------------------------------
    def _header(self, crumb, hl):
        y0 = self.h
        ax = self.ax
        ax.plot([0, self.w], [y0 + 0.35, y0 + 0.35], color="#9a9a9a", lw=0.5, zorder=1)
        self.t(0.2, y0 + HB - 2.0, crumb, ha="left", size=FS_S, color=MUTED, family=MONO)
        mini_overview(self, self.w - 27.2, y0 + 0.95, hl)

    # ---- output --------------------------------------------------------------
    def autoplace(self, margin=0.12):
        """Move each movable label to its first candidate spot that touches no line
        and no other label (the original spot counts as candidate zero)."""
        if not self._movable:
            return
        self.fig.canvas.draw()
        r = self.fig.canvas.get_renderer()
        inv = self.ax.transData.inverted()
        segs = _segments(self)

        def box(art):
            bb = art.get_window_extent(r)
            (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
            return (x0 - margin, y0 - margin, x1 + margin, y1 + margin)

        def clear(art):
            b = box(art)
            if b[0] < 0 or b[2] > self.w or b[1] < self.ax.get_ylim()[0] or b[3] > self.H:
                return False
            if any(_seg_hits_box(p0, p1, b) for p0, p1, _ in segs):
                return False
            for other in self.ax.texts:
                if other is art or not other.get_text().strip():
                    continue
                o = box(other)
                if b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3]:
                    return False
            return True

        for art, x, y, cand in self._movable:
            for dx, dy in [(0.0, 0.0)] + cand:
                art.set_position((x + dx, y + dy))
                if clear(art):
                    break
            else:
                art.set_position((x, y))
        self._movable = []

    def save(self, path_stem, dpi=330):
        self.autoplace()
        for ext in ("png", "pdf", "svg"):
            self.fig.savefig(f"{path_stem}.{ext}", dpi=dpi if ext == "png" else None, facecolor="white")
        plt.close(self.fig)


def mini_overview(d: Diagram, x0, y0, hl):
    """A small map of the whole design with the current block highlighted, so
    every block figure shows where it sits in the overall design."""
    fs = 4.1

    def mb(key, x, y, w, h, s, lw=0.5):
        on = key in hl
        d.ax.add_patch(
            Rectangle(
                (x0 + x, y0 + y),
                w,
                h,
                fc=HI if on else WHITE,
                ec=INK if on else "#8a8a8a",
                lw=lw if not on else 0.7,
                zorder=3,
            )
        )
        d.t(
            x0 + x + w / 2,
            y0 + y + h / 2,
            s,
            size=fs,
            color=INK if on else "#555555",
            weight="bold" if on else "normal",
            z=9,
        )

    def ml(pts):
        d.ax.plot([x0 + p[0] for p in pts], [y0 + p[1] for p in pts], color="#8a8a8a", lw=0.45, zorder=2)

    mb("host", 0, 0.5, 3.4, 3.6, "host")
    d.ax.add_patch(
        Rectangle(
            (x0 + 4.3, y0),
            22.7,
            4.6,
            fc=SHADE if "fpga" not in hl else HI,
            ec="#8a8a8a",
            lw=0.45,
            ls=(0, (3, 1.5)),
            zorder=1,
        )
    )
    d.t(x0 + 4.45, y0 + 4.95, "FPGA", size=fs - 0.3, ha="left", color="#666666")
    mb("clk", 4.7, 0.4, 2.3, 3.8, "clk\nrst")
    mb("link", 7.4, 2.45, 3.3, 1.75, "UART\nCOBS")
    mb("eth", 7.4, 0.4, 3.3, 1.75, "ETH\nUDP")
    mb("cmd", 11.1, 0.4, 2.9, 3.8, "cmd\nproc")
    mb("mem", 14.4, 0.4, 2.7, 3.8, "scratch\npad")
    d.ax.add_patch(
        Rectangle((x0 + 17.5, y0 + 0.2), 9.2, 4.2, fc=HI if "kern" in hl else WHITE, ec="#8a8a8a", lw=0.45, zorder=2)
    )
    d.t(
        x0 + 22.1,
        y0 + 3.85,
        "kernel_engine",
        size=fs - 0.2,
        color="#555555",
        weight="bold" if "kern" in hl else "normal",
    )
    mb("fpu", 17.9, 0.5, 4.0, 2.8, "FPU")
    mb("evu", 22.3, 0.5, 4.0, 2.8, "EVU")
    ml([(3.4, 2.3), (4.3, 2.3)])
    ml([(10.7, 3.3), (11.1, 3.3)])
    ml([(10.7, 1.3), (11.1, 1.3)])
    ml([(14.0, 2.3), (14.4, 2.3)])
    ml([(17.1, 2.3), (17.5, 2.3)])


# ---- extra symbols, bolted on as methods ------------------------------------
def _andgate(self, x, y, w=2.6, h=2.6, inv_out=False):
    """AND gate, inputs on the left, output on the right. Returns (in_hi, in_lo, out)."""
    from matplotlib.patches import Wedge

    r = h / 2
    self.ax.plot([x + w - r, x, x, x + w - r], [y, y, y + h, y + h], color=INK, lw=LW, zorder=3)
    self.ax.add_patch(Wedge((x + w - r, y + r), r, -90, 90, fc=WHITE, ec=INK, lw=LW, zorder=3))
    self.ax.add_patch(Rectangle((x, y), w - r, h, fc=WHITE, ec="none", zorder=2))
    return (x, y + h * 0.72), (x, y + h * 0.28), (x + w, y + r)


def _buffer(self, x, y, w=2.0, h=1.8, label=None):
    """Clock buffer (BUFG) triangle pointing right, centred vertically on y."""
    self.ax.add_patch(
        Polygon([(x, y - h / 2), (x, y + h / 2), (x + w, y)], closed=True, fc=WHITE, ec=INK, lw=LW, zorder=3)
    )
    if label:
        self.t(x + w * 0.38, y - h / 2 - 0.55, label, size=FS_S - 1.0, color=MUTED)
    return (x, y), (x + w, y)


def _pin(self, x, y, name, side="l", size=FS_S - 0.3):
    """An FPGA pin: a small square pad with its name outside it."""
    s = 0.7
    self.ax.add_patch(Rectangle((x - s / 2, y - s / 2), s, s, fc=WHITE, ec=INK, lw=0.7, zorder=5))
    if side == "l":
        self.t(x - 0.7, y, name, ha="right", size=size, family=MONO)
    else:
        self.t(x + 0.7, y, name, ha="left", size=size, family=MONO)
    return (x, y)


Diagram.andgate = _andgate
Diagram.buffer = _buffer
Diagram.pin = _pin


# ---- layout checker -----------------------------------------------------------
def _segments(d):
    """Every drawn edge in data coordinates: wires, box outlines, arrows, circles."""
    from matplotlib.lines import Line2D  # noqa: F401

    d.ax.transData.inverted()
    segs = []
    for ln in d.ax.lines:
        if ln.get_gid() == "grid":
            continue
        xs, ys = ln.get_xdata(), ln.get_ydata()
        pts = list(zip(xs, ys, strict=True))
        segs += [(pts[i], pts[i + 1], "wire") for i in range(len(pts) - 1)]
    for p in d.ax.patches:
        ec = p.get_edgecolor()
        if ec is None or (len(ec) == 4 and ec[3] == 0) or p.get_linewidth() == 0:
            continue
        if isinstance(p, FancyArrowPatch):
            path = p.get_path()
            polys = path.to_polygons(closed_only=False)  # already in data coordinates
            kind = "arrow"
        else:
            path = p.get_path().transformed(p.get_patch_transform())
            polys = path.to_polygons(closed_only=False)
            kind = type(p).__name__
        for poly in polys:
            pts = [tuple(v) for v in poly]
            segs += [(pts[i], pts[i + 1], kind) for i in range(len(pts) - 1)]
    return segs


def _seg_hits_box(p0, p1, box):
    """Liang-Barsky clip: does segment p0-p1 pass through the rectangle?"""
    x0, y0, x1, y1 = box
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, p0[0] - x0), (dx, x1 - p0[0]), (-dy, p0[1] - y0), (dy, y1 - p0[1])):
        if p == 0:
            if q < 0:
                return False
        else:
            r = q / p
            if p < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                return False
    return True


def check_layout(d, margin=0.05):
    """Return a list of (label, problem) for labels that touch any line or overlap
    another label. margin (units) shrinks each label box so glyph padding doesn't count."""
    d.autoplace()
    fig = d.fig
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    inv = d.ax.transData.inverted()
    boxes = []
    for t in d.ax.texts:
        s = t.get_text()
        if not s.strip():
            continue
        bb = t.get_window_extent(r)
        (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
        boxes.append((s, (x0 + margin, y0 + margin, x1 - margin, y1 - margin)))
    segs = _segments(d)
    issues = []
    for s, b in boxes:
        if b[0] >= b[2] or b[1] >= b[3]:
            continue
        if b[0] < 0 or b[2] > d.w or b[1] < d.ax.get_ylim()[0] or b[3] > d.H:
            issues.append((s, "runs off the figure edge", b))
        hit = [k for p0, p1, k in segs if _seg_hits_box(p0, p1, b)]
        if hit:
            issues.append((s, f"touches {sorted(set(hit))}", b))
    # wires must not cross a block's interior (ending on its edge is fine)
    rects = []
    for p in d.ax.patches:
        if isinstance(p, Rectangle) and p.get_gid() == "box":
            x, y = p.get_xy()
            rects.append((x + 0.2, y + 0.2, x + p.get_width() - 0.2, y + p.get_height() - 0.2))
    for ln in d.ax.lines:
        if ln.get_gid() == "grid":
            continue
        pts = list(zip(ln.get_xdata(), ln.get_ydata(), strict=True))
        for i in range(len(pts) - 1):
            for rb in rects:
                if rb[0] < rb[2] and rb[1] < rb[3] and _seg_hits_box(pts[i], pts[i + 1], rb):
                    issues.append(
                        (
                            f"wire {pts[i][0]:.1f},{pts[i][1]:.1f} → {pts[i + 1][0]:.1f},{pts[i + 1][1]:.1f}",
                            f"crosses box at ({rb[0]:.1f}, {rb[1]:.1f})",
                            rb,
                        )
                    )
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i][1], boxes[j][1]
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                issues.append((boxes[i][0], f"overlaps label {boxes[j][0]!r}", a))
    return issues
