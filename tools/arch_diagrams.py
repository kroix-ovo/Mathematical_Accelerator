"""Architecture figures for docs/architecture, drawn from the RTL in hw/rtl.

Every figure here follows one module's source: its pipeline stages are the
always_ff blocks in that file, its memories have the sizes declared there, and
its muxes are the ?: and case statements that steer data. When I change a
module, its figure function below is what needs the matching change.

Each block figure carries a header band: the module path on the left, and on
the right a small map of the whole design with this block highlighted.

Needs matplotlib (the system Python on this laptop has it; the repo .venv
doesn't):
    python tools/arch_diagrams.py                  # all figures
    python tools/arch_diagrams.py --only fp_addsub # one figure
Output goes to docs/architecture/figures as PNG (for the .docx), PDF and SVG.
"""

from __future__ import annotations

import argparse
import pathlib
from itertools import pairwise

from archdraw import CTRL, FS, FS_S, HI, INK, MEM, MONO, MUTED, REG, SHADE, WHITE, Diagram
from matplotlib.patches import Rectangle

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "architecture" / "figures"

FIGURES = {}


def figure(name):
    def deco(fn):
        FIGURES[name] = fn
        return fn

    return deco


def hreg(d: Diagram, y, x0, x1, label, h=0.8):
    """A horizontal pipeline register spanning a top-to-bottom datapath."""
    d.ax.add_patch(Rectangle((x0, y - h / 2), x1 - x0, h, fc=REG, ec=INK, lw=0.7, zorder=4))
    d.clock_tri(x0 + 0.9, y - h / 2, 0.8)
    d.t(x0 - 0.4, y, label, ha="right", size=FS_S + 0.2, weight="bold")


def vreg(d: Diagram, x, y0, y1, label, w=0.8, size=FS_S + 0.2, lab_y=None):
    """A vertical pipeline register spanning a left-to-right datapath."""
    return d.pipereg(x, y0, y1, label, w=w, size=size, lab_y=lab_y)


def lane(d, x, y0, y1, color=INK, **kw):
    d.wire([(x, y0), (x, y1)], arrow=False, color=color, **kw)


def io(d, x, y, s, va="bottom", ha="center", color=INK, size=FS_S):
    d.t(x, y, s, size=size, family=MONO, va=va, ha=ha, color=color)


# =====================================================================
# fp_addsub: six stages, top to bottom
# =====================================================================
@figure("fp_addsub")
def fig_addsub():
    d = Diagram(
        65, 77, crumb="nexys_top › accel_core › kernel_engine › fpu › fp_addsub\nhw/rtl/fp/fp_addsub.sv", hl={"fpu"}
    )
    X0, X1 = 5.0, 64.4
    LV, LSP, LSG, LEX = 6.0, 8.2, 11.5, 18.5  # side lanes and the exponent lane
    d.t(9.6, 76.4, "side band", size=FS_S, color=MUTED)
    d.t(22.0, 76.4, "exponent", size=FS_S, color=MUTED)
    d.t(46.5, 76.4, "significand", size=FS_S, color=MUTED)
    io(d, 36.0, 74.3, "in_a")
    io(d, 54.5, 74.3, "in_b")
    io(d, 63.4, 74.3, "in_sub", color=CTRL)
    io(d, 6.0, 74.3, "in_valid, in_tag", ha="left")

    # ---- stage 1: unpack, specials, swap so |x| >= |y| ----
    d.box(
        7.2,
        63.4,
        6.4,
        9.6,
        "special",
        sub="NaN → qNaN\n(NV if sNaN)\n+∞ + −∞ →\nqNaN, NV\n±∞ passes",
        fill=SHADE,
        size=FS_S + 0.4,
        subsize=FS_S - 0.6,
    )
    cmp_ = d.logic(28.0, 68.6, 15.0, 2.9, "|a| ≥ |b_adj| ?   (bits 30:0)")
    badj = d.logic(47.0, 68.6, 15.0, 2.9, "b_adj = {b₃₁ ⊕ sub, b₃₀..₀}")
    d.logic(15.4, 63.6, 46.6, 2.9, "swap:  x = operand with the larger magnitude,  y = the other")
    exx = d.logic(15.4, 59.4, 6.2, 2.4, "exp_eff(x)")
    exy = d.logic(22.4, 59.4, 6.2, 2.4, "exp_eff(y)")
    mx = d.logic(31.0, 59.4, 12.0, 2.4, "mant24(x) = 1.f")
    my = d.logic(49.0, 59.4, 12.0, 2.4, "mant24(y) = 1.f")
    d.logic(9.4, 57.2, 4.2, 4.2, "sx\neff_sub\n= sx ⊕ sy", size=FS_S - 0.9)
    d.wire([(36.0, 74.2), cmp_.T(8.0 / 15.0)], dots=[(36.0, 72.6)])
    d.wire([(36.0, 72.6), (25.0, 72.6), (25.0, 66.5)], bus=32, bus_seg=1, bus_t=0.3)
    d.wire([(54.5, 74.2), badj.T(0.5)], bus=32, bus_t=0.45)
    d.cwire([(63.4, 74.2), (63.4, 70.05), badj.R()])
    d.wire([badj.L(), cmp_.R()])
    d.wire([(56.0, 68.6), (56.0, 66.5)])
    d.cwire([(35.5, 68.6), (35.5, 66.5)])
    d.t(36.0, 67.55, "a_big", size=FS_S - 0.4, color=CTRL, ha="left", family=MONO)
    for b in (exx, exy, mx, my):
        d.wire([(b.cx, 63.6), b.T()])
    d.wire([(15.4, 64.4), (14.6, 64.4), (14.6, 59.3), (13.6, 59.3)])
    d.op(25.5, 56.6, "−", r=0.95)
    d.wire([exx.B(), (exx.cx, 56.6), (24.55, 56.6)], dots=[(exx.cx, 56.6)])
    d.wire([exy.B(), (25.5, 57.55)])
    sat = d.logic(27.6, 55.4, 6.2, 2.4, "min(·, 31)")
    d.wire([(26.45, 56.6), sat.L()])
    lane(d, LV, 74.2, 53.0)
    lane(d, LSP, 63.4, 53.0)
    lane(d, LSG, 57.2, 53.0)
    lane(d, LEX, 56.6, 53.0)
    hreg(d, 53.0, X0, X1, "S1")

    # ---- stage 2: align y to x's exponent ----
    shf = d.logic(46.0, 46.0, 17.0, 4.4, "align:  {my, 32'b0} >> d\nkeep 3 low bits; OR the rest → sticky")
    xg = d.logic(32.6, 46.0, 9.8, 2.6, "x = {mx, 3'b000}")
    d.wire([my.B(), (55.0, 50.4)], bus=24, bus_t=0.86)
    d.wire([mx.B(), (37.0, 48.6)], bus=24, bus_t=0.74)
    d.wire([sat.B(), (30.7, 49.4), shf.L(3.4 / 4.4)], bus="d ≤ 31", bus_seg=0, bus_t=0.62)
    for x in (LV, LSP, LSG, LEX):
        lane(d, x, 53.0, 43.0)
    hreg(d, 43.0, X0, X1, "S2")

    # ---- stage 3: add or subtract, count leading zeros ----
    ins, aout = d.alu(41.5, 34.4, 6.0, 6.8, "±", size=FS + 2)
    d.wire([xg.B(0.5), (37.5, 35.9), (41.5, 35.9)], bus=27, bus_seg=0, bus_t=0.58)
    d.wire([shf.B(), (54.5, 41.0), (40.0, 41.0), (40.0, 39.7), (41.5, 39.7)], bus=27, bus_seg=1, bus_t=0.3)
    d.cwire([(LSG, 43.0), (LSG, 34.2), (44.5, 34.2), (44.5, 35.3)], hops=[(LEX, 34.2)])
    d.t(28.0, 34.75, "eff_sub", size=FS_S - 0.4, color=CTRL, family=MONO)
    lzc = d.logic(51.0, 35.6, 10.0, 2.6, "LZC28 → lz")
    d.wire([aout, (49.4, 37.8), (49.4, 36.9), lzc.L()], dots=[(49.4, 37.8)])
    d.t(48.5, 38.4, "28", size=FS_S - 0.7)
    for x in (LV, LSP, LEX):
        lane(d, x, 43.0, 33.0)
    lane(d, LSG, 34.2, 33.0)
    hreg(d, 33.0, X0, X1, "S3")

    # ---- stage 4: renormalize ----
    norm = d.logic(
        38.0, 24.6, 24.0, 5.4, "renormalize\nsum[27] = 1:  >> 1, fold the lost bit into sticky\nelse:  << (lz − 1)"
    )
    eadj = d.logic(15.4, 24.6, 13.2, 5.4, "exponent\nsum[27] = 1:  e + 1\nelse:  e − lz + 1")
    zero = d.logic(9.4, 24.6, 4.2, 5.4, "sum = 0?\nsign\nrule", size=FS_S - 0.9)
    d.wire([(49.4, 37.8), (49.4, 30.0)], hops=[])
    d.wire([lzc.B(), (56.0, 30.0)], dots=[(56.0, 31.0)])
    d.wire([(56.0, 31.0), (31.0, 31.0), (31.0, 27.3), eadj.R()], hops=[(49.4, 31.0)])
    d.wire([(LEX, 33.0), (LEX, 30.0)])
    d.wire([(LSG, 33.0), (LSG, 30.0)])
    d.busmark(49.4, 31.9, 28, horiz=False)
    d.busmark(56.0, 31.9, 6, horiz=False)
    for x in (LV, LSP):
        lane(d, x, 33.0, 23.0)
    d.t(50.5, 23.95, "sig[25:0] = 1.f, G, S", size=FS_S - 0.5, ha="left")
    hreg(d, 23.0, X0, X1, "S4")

    # ---- stage 5: first half of rounding ----
    rpre = d.box(
        15.4,
        15.0,
        46.6,
        5.0,
        "round_pre  (fp_pkg)",
        sub="exp < 1:  subnormal, shift right by (1 − exp) keeping sticky;  decide tininess after rounding",
        size=FS_S + 0.4,
    )
    d.logic(7.2, 15.0, 6.4, 5.0, "bypass =\nspecial | zero;\nres = special\n? res : ±0", size=FS_S - 0.9)
    d.wire([eadj.B(), (eadj.cx, 20.0)])
    d.wire([norm.B(), (norm.cx, 20.0)])
    d.wire([zero.B(), (11.5, 20.0)])
    d.wire([(LSP, 23.0), (LSP, 20.0)])
    lane(d, LV, 23.0, 13.0)
    hreg(d, 13.0, X0, X1, "S5")

    # ---- stage 6: second half of rounding, output register ----
    rpost = d.box(
        22.0,
        5.8,
        30.0,
        4.8,
        "round_post  (fp_pkg)",
        sub="RNE increment, carry, overflow → ±∞, pack, flags",
        size=FS_S + 0.4,
    )
    ins, out, sel = d.mux(56.4, 4.8, 2.6, 6.8, labels=("0", "1"))
    d.wire([rpre.B(), rpost.T((38.7 - 22.0) / 30.0)])
    d.wire([(52.0, ins[0][1]), ins[0]])
    d.wire([(9.0, 15.0), (9.0, 4.9), (55.2, 4.9), (55.2, ins[1][1]), ins[1]])
    d.t(30.0, 4.35, "special result and flags", size=FS_S - 0.6, color=MUTED)
    d.cwire([(12.0, 15.0), (12.0, 3.55), (57.7, 3.55), sel])
    d.t(14.6, 3.0, "bypass", size=FS_S - 0.4, color=CTRL, family=MONO)
    d.wire([out, (61.6, out[1]), (61.6, 0.4)], bus=32 + 5, bus_seg=1, bus_t=0.25)
    lane(d, LV, 13.0, 0.4)
    hreg(d, 2.2, X0, X1, "S6")
    io(d, 60.9, 0.0, "out_result, out_flags", ha="right", va="bottom")
    io(d, 6.6, 0.0, "out_valid, out_tag", ha="left", va="bottom")
    return d


# =====================================================================
# fp_mul: six stages, top to bottom
# =====================================================================
@figure("fp_mul")
def fig_mul():
    d = Diagram(65, 76, crumb="nexys_top › accel_core › kernel_engine › fpu › fp_mul\nhw/rtl/fp/fp_mul.sv", hl={"fpu"})
    X0, X1 = 5.0, 64.4
    LV, LCT, LRS, LSG = 5.8, 8.0, 10.0, 12.0  # valid/tag, special (control), result, sign
    d.t(9.6, 75.4, "side band", size=FS_S, color=MUTED)
    d.t(21.0, 75.4, "exponent", size=FS_S, color=MUTED)
    d.t(46.5, 75.4, "significand", size=FS_S, color=MUTED)
    io(d, 32.0, 73.3, "in_a")
    io(d, 48.0, 73.3, "in_b")
    io(d, LV, 73.3, "in_valid, in_tag", ha="left")
    # ---- stage 1: unpack, count leading zeros, special values ----
    d.box(
        6.6,
        58.0,
        6.8,
        13.0,
        "special,\nsign",
        sub="sign = a₃₁ ⊕ b₃₁\n\nNaN → qNaN\n∞ × 0 → qNaN,\nNV\n∞ → ±∞\n0 → ±0 (exact)",
        fill=SHADE,
        size=FS_S + 0.2,
        subsize=FS_S - 0.9,
    )
    ea = d.logic(14.5, 63.0, 6.0, 2.4, "exp_eff(a)")
    eb = d.logic(21.0, 63.0, 6.0, 2.4, "exp_eff(b)")
    ma = d.logic(29.0, 63.0, 6.0, 2.4, "mant24(a)")
    la = d.logic(36.0, 63.0, 6.0, 2.4, "LZC24(a)")
    mb = d.logic(45.0, 63.0, 6.0, 2.4, "mant24(b)")
    lb = d.logic(52.0, 63.0, 6.0, 2.4, "LZC24(b)")
    d.wire([(32.0, 73.2), ma.T()], bus=32, bus_t=0.25, dots=[(32.0, 69.4)])
    d.wire([(32.0, 69.4), (ea.cx, 69.4), ea.T()])
    d.wire([(32.0, 69.4), (la.cx, 69.4), la.T()])
    d.wire([(48.0, 73.2), mb.T()], bus=32, bus_t=0.25, dots=[(48.0, 67.6)])
    d.wire([(48.0, 67.6), (eb.cx, 67.6), eb.T()], hops=[(ma.cx, 67.6), (la.cx, 67.6)])
    d.wire([(48.0, 67.6), (lb.cx, 67.6), lb.T()])
    for x in (LV,):
        lane(d, x, 73.2, 55.0)
    lane(d, LCT, 58.0, 55.0, color=CTRL)
    lane(d, LRS, 58.0, 55.0)
    lane(d, LSG, 58.0, 55.0)
    for b in (ea, eb, ma, la, mb, lb):
        lane(d, b.cx, 63.0, 55.0)
    hreg(d, 55.0, X0, X1, "S1")
    # ---- stage 2: normalize subnormal inputs, add exponents ----
    d.logic(14.5, 47.0, 13.5, 5.0, "e = ea − lza\n+ eb − lzb − 127")
    na = d.logic(29.0, 47.0, 13.0, 5.0, "ma << lza\n(subnormal → 1.f)")
    nb = d.logic(45.0, 47.0, 13.0, 5.0, "mb << lzb\n(subnormal → 1.f)")
    for b in (ea, eb):
        d.wire([(b.cx, 55.0), (b.cx, 52.0)])
    for b in (ma, la, mb, lb):
        d.wire([(b.cx, 55.0), (b.cx, 52.0)])
    d.wire([(la.cx, 53.8), (26.0, 53.8), (26.0, 52.0)], dots=[(la.cx, 53.8)], hops=[(ma.cx, 53.8)])
    d.wire(
        [(lb.cx, 53.0), (27.2, 53.0), (27.2, 52.0)],
        dots=[(lb.cx, 53.0)],
        hops=[(mb.cx, 53.0), (la.cx, 53.0), (ma.cx, 53.0)],
    )
    for x in (LV, LRS, LSG):
        lane(d, x, 55.0, 26.6)
    lane(d, LCT, 55.0, 26.6, color=CTRL)
    hreg(d, 45.0, X0, X1, "S2")
    # ---- stages 3 and 4: the multiply, inside two DSP48E1 slices ----
    d.ax.add_patch(Rectangle((29.0, 28.6), 29.0, 14.6, fc=SHADE, ec=INK, lw=0.8, zorder=2))
    d.t(43.5, 41.6, "24 × 24 multiply", size=FS_S + 0.6, weight="bold")
    d.t(43.5, 39.0, "Vivado maps a·b and the two registers after it\nonto two DSP48E1 slices", size=FS_S - 0.5)
    d.t(43.5, 31.6, "48-bit product, in [2⁴⁶, 2⁴⁸)", size=FS_S - 0.5)
    d.wire([na.B(), (na.cx, 43.2)], bus=24, bus_t=0.82)
    d.wire([nb.B(), (nb.cx, 43.2)], bus=24, bus_t=0.82)
    inc = d.logic(20.0, 29.2, 8.0, 3.2, "e + 1", size=FS_S)
    d.wire([(17.0, 47.0), (17.0, 22.6)], arrow=False, dots=[(17.0, 34.2)])
    d.wire([(17.0, 34.2), (24.0, 34.2), inc.T()])
    d.wire([inc.B(), (24.0, 24.4)], arrow=False)
    hreg(d, 36.0, X0, X1, "S3")
    d.wire([(43.5, 28.6), (43.5, 25.2)], bus=48, bus_t=0.5)
    hreg(d, 27.0, X0, X1, "S4")
    # ---- stage 5: pick the 25-bit window, first half of rounding ----
    sel = d.logic(
        29.0,
        19.6,
        29.0,
        5.6,
        "prod[47] = 1:  keep [47:23],  exp = e + 1\nelse:  keep [46:22],  exp = e\nOR the lower bits → sticky",
    )
    d.wire([(24.0, 24.4), (24.0, 23.6), (29.0, 23.6)])
    d.wire([(17.0, 22.6), (17.0, 21.4), (29.0, 21.4)])
    d.t(25.9, 24.1, "e+1", size=FS_S - 0.6, family=MONO)
    d.t(18.0, 21.9, "e", size=FS_S - 0.6, family=MONO, ha="left")
    d.box(14.5, 14.4, 43.5, 3.8, "round_pre  (fp_pkg)", sub="subnormal shift and tininess", size=FS_S + 0.4)
    d.wire([sel.B(), (sel.cx, 18.2)])
    d.wire([(LSG, 26.6), (LSG, 16.3), (14.5, 16.3)])
    for x in (LV, LRS):
        lane(d, x, 26.6, 12.6)
    lane(d, LCT, 26.6, 12.6, color=CTRL)
    hreg(d, 12.6, X0, X1, "S5")
    # ---- stage 6: second half of rounding, output register ----
    d.box(22.0, 5.4, 30.0, 4.6, "round_post  (fp_pkg)", sub="RNE, carry, overflow, pack, flags", size=FS_S + 0.4)
    ins, out, s = d.mux(56.4, 4.6, 2.6, 6.6)
    d.wire([(36.2, 14.4), (36.2, 10.0)])
    d.wire([(52.0, ins[0][1]), ins[0]])
    d.wire([(LRS, 12.6), (LRS, 4.1), (55.0, 4.1), (55.0, ins[1][1]), ins[1]])
    d.cwire([(LCT, 12.6), (LCT, 3.3), (s[0], 3.3), s])
    d.t(30.0, 4.55, "special result and flags", size=FS_S - 0.6, color=MUTED, va="bottom")
    d.t(9.0, 7.6, "special", size=FS_S - 0.9, color=CTRL, family=MONO, rot=90)
    d.wire([out, (61.8, out[1]), (61.8, 0.2)], bus=37, bus_seg=1, bus_t=0.3)
    lane(d, LV, 12.6, 0.2)
    hreg(d, 1.9, X0, X1, "S6")
    io(d, 61.2, -0.15, "out_result, out_flags", ha="right", va="bottom")
    io(d, 6.4, -0.15, "out_valid, out_tag", ha="left", va="bottom")
    return d


# =====================================================================
# fp_misc: conversions, min/max, compares, MOVE
# =====================================================================
@figure("fp_misc")
def fig_misc():
    d = Diagram(
        65, 66, crumb="nexys_top › accel_core › kernel_engine › fpu › fp_misc\nhw/rtl/fp/fp_misc.sv", hl={"fpu"}
    )
    X0, X1 = 5.0, 64.4
    LV = 5.8
    io(d, 33.0, 64.3, "in_op, in_a, in_b")
    io(d, LV, 64.3, "in_valid, in_tag", ha="left")
    dec = d.logic(8.0, 59.6, 55.5, 2.8, "op decode (5 bits): one path per group of ops")
    d.wire([(33.0, 64.2), dec.T((33.0 - 8.0) / 55.5)])
    cols = [  # x, width, title, subtitle, stage-1 work
        (8.0, 11.5, "I2F", "int32 → fp32", "|int| and LZC32\n(−2³¹ wraps to\n0x8000_0000)"),
        (20.5, 11.5, "F2I", "fp32 → int32", "line up 1.f by e:\ninteger part, G,\nsticky; ≥ 2³¹ or\nNaN saturates, NV"),
        (33.0, 11.0, "MIN, MAX", "IEEE minimumNumber,\nmaximumNumber", "−0 < +0;\na NaN loses\nto a number"),
        (45.0, 10.0, "EQ, LT, LE", "result 0 or 1", "EQ quiet;\nLT, LE signal\non any NaN"),
        (56.0, 7.5, "MOVE / other", "EVU LOAD; 18–30", "MOVE: a,\nno flags;\nelse qNaN,\nNV"),
    ]
    for x, w, name, sub, body in cols:
        wx = x + 0.9
        d.wire([(wx, 59.6), (wx, 50.6)])
        d.t(wx + 0.6, 57.9, name, size=FS_S + 0.1, weight="bold", ha="left")
        d.t(wx + 0.6, 55.4, sub, size=FS_S - 1.0, color=MUTED, ha="left")
        d.logic(x, 43.6, w, 7.0, body, size=FS_S - 0.9)
    # results decided in stage 1 merge into s1_res / s1_fl
    d.logic(26.0, 39.4, 37.5, 2.4, "s1_res, s1_fl, done ← case (op)", size=FS_S - 0.3)
    for x, w, *_ in cols[2:]:
        d.wire([(x + w / 2, 43.6), (x + w / 2, 41.8)])
    d.wire([(29.3, 43.6), (29.3, 41.8)])
    d.t(29.6, 42.7, "F2I special", size=FS_S - 1.1, ha="left", color=MUTED)
    lane(d, LV, 64.2, 6.8)
    hreg(d, 37.4, X0, X1, "S1")
    # stage 2
    i2 = d.logic(8.0, 29.4, 11.5, 5.6, "|int| << lz:\nleading 1 → bit 31;\nexp = 158 − lz", size=FS_S - 0.9)
    f2 = d.logic(20.5, 29.4, 11.5, 5.6, "inc = G·(S + LSB)\nmag = int + inc\n±mag, NX", size=FS_S - 0.9)
    d.wire([(13.75, 43.6), i2.T()])
    d.wire([(24.0, 43.6), (24.0, 35.0)])
    d.t(24.4, 36.0, "int, G, S", size=FS_S - 1.0, ha="left", color=MUTED)
    ins, out, s = d.mux(36.0, 28.4, 2.6, 7.0, labels=("0", "1"))
    d.wire([(44.75, 39.4), (44.75, 36.4), (34.6, 36.4), (34.6, ins[0][1]), ins[0]])
    d.wire([(f2.x2, ins[1][1]), ins[1]])
    d.cwire([(s[0], 26.4), s])
    d.t(39.2, 27.5, "F2I and not done", size=FS_S - 1.0, color=CTRL, ha="left", va="bottom")
    d.wire([out, (44.75, out[1]), (44.75, 27.1)], arrow=False)
    d.wire([i2.B(), (13.75, 27.1)], arrow=False)
    hreg(d, 26.6, X0, X1, "S2")
    # stage 3
    i3 = d.logic(8.0, 19.4, 11.5, 4.6, "round_pre", size=FS_S)
    byp = d.logic(28.0, 19.4, 33.5, 4.6, "res = done ? res : +0\nbypass = done | zero", size=FS_S - 0.4, fill=SHADE)
    d.wire([(13.75, 26.2), i3.T()])
    d.wire([(44.75, 26.2), byp.T((44.75 - 28.0) / 33.5)])
    d.wire([i3.B(), (13.75, 17.8)], arrow=False)
    d.wire([(40.0, 19.4), (40.0, 17.8)], arrow=False)
    d.wire([(52.0, 19.4), (52.0, 17.8)], arrow=False, color=CTRL)
    hreg(d, 17.4, X0, X1, "S3")
    # stage 4
    i4 = d.logic(8.0, 10.6, 11.5, 4.4, "round_post", size=FS_S)
    ins, out, s = d.mux(36.0, 9.4, 2.6, 6.8, labels=("1", "0"))
    d.wire([(13.75, 17.0), i4.T()])
    d.wire([(i4.x2, ins[1][1]), ins[1]])
    d.wire([(40.0, 17.0), (40.0, 16.2), (35.0, 16.2), (35.0, ins[0][1]), ins[0]])
    d.cwire([(52.0, 17.0), (52.0, 8.6), (s[0], 8.6), s])
    d.t(52.5, 12.6, "bypass", size=FS_S - 0.6, color=CTRL, family=MONO, ha="left")
    d.wire([out, (44.0, out[1]), (44.0, 0.2)])
    hreg(d, 6.8, X0, X1, "S4")
    hreg(d, 4.6, X0, X1, "S5")
    hreg(d, 2.4, X0, X1, "S6")
    d.t(
        6.6,
        5.7,
        "S5 and S6 only delay the result, so every pipelined unit has latency 6",
        size=FS_S - 0.8,
        color=MUTED,
        ha="left",
        bg=WHITE,
    )
    lane(d, LV, 6.8, 0.2)
    io(d, 44.6, -0.15, "out_result, out_flags", ha="left", va="bottom")
    io(d, 6.4, -0.15, "out_valid, out_tag", ha="left", va="bottom")
    return d


# =====================================================================
# Rounding: fp_pkg round_pre / round_post
# =====================================================================
@figure("rounding")
def fig_rounding():
    d = Diagram(65, 52, crumb="fp_pkg (used by every FPU unit and fp_accum)\nhw/rtl/fp/fp_pkg.sv", hl={"fpu", "evu"})
    # (a) hand-over format
    d.t(1.0, 51.0, "(a) What every unit hands to rounding", size=FS_S + 0.6, ha="left", weight="bold")
    d.fields(
        8.0,
        45.4,
        0,
        3.0,
        [
            ("sign", 4.0, "", SHADE),
            ("exp (12-bit signed, biased)", 16.0, "", None),
            ("1", 3.0, "[25]", None),
            ("fraction f (23 bits)", 18.0, "[24:2]", None),
            ("G", 3.0, "[1]", MEM),
            ("S", 3.0, "[0]", MEM),
        ],
    )
    d.t(
        52.0,
        44.6,
        "guard = first bit below the kept LSB;  sticky = OR of everything below G",
        size=FS_S - 0.5,
        va="top",
        color=MUTED,
    )
    d.t(8.0, 44.6, "value = 1.f × 2^(exp − 127)", size=FS_S - 0.5, va="top", ha="left", color=MUTED)
    # (b) datapath
    d.t(1.0, 40.6, "(b) round_pre | register | round_post", size=FS_S + 0.6, ha="left", weight="bold")
    io(d, 14.0, 37.6, "exp")
    io(d, 36.0, 37.6, "sig[25:0]")
    io(d, 4.0, 37.6, "sign", ha="left")
    cmpb = d.logic(8.0, 32.2, 12.0, 2.8, "exp < 1 ?  (subnormal)")
    shr = d.logic(24.0, 30.6, 24.0, 4.4, "shr_sticky26(sig, 1 − exp)\nright shift; shifted-out ones → bit 0")
    tiny = d.logic(51.0, 30.6, 12.5, 4.4, "tiny =\nnot (exp = 0, all 1s,\nrounds up)", size=FS_S - 0.6)
    ins, out, sel = d.mux(31.0, 25.6, 2.4, 4.0, labels=("0", "1"))
    d.wire([(14.0, 37.5), cmpb.T(0.5)])
    d.wire([(36.0, 37.5), shr.T(0.5)], dots=[(36.0, 36.3)])
    d.wire([(36.0, 36.3), (57.25, 36.3), tiny.T(0.5)])
    d.wire([(36.0, 36.3), (22.8, 36.3), (22.8, ins[0][1]), ins[0]])
    d.wire([(29.0, 30.6), (29.0, 26.9), ins[1]])
    d.cwire([cmpb.B(), (14.0, 24.2), (sel[0], 24.2), sel])
    d.t(14.6, 23.8, "sub", size=FS_S - 0.4, color=CTRL, family=MONO, va="top", ha="left")
    d.wire([out, (36.0, out[1]), (36.0, 22.4)], arrow=False)
    d.wire([tiny.B(), (57.25, 22.4)], arrow=False)
    d.wire([(14.0, 24.2), (14.0, 22.4)], arrow=False, color=CTRL)
    lane(d, 4.0, 37.5, 22.4)
    d.wire([(14.0, 36.9), (6.4, 36.9), (6.4, 22.4)], arrow=False, dots=[(14.0, 36.9)])
    d.t(6.9, 27.6, "exp", size=FS_S - 0.5, family=MONO, ha="left")
    hreg(d, 22.0, 3.0, 64.0, "")
    d.t(
        46.6,
        21.0,
        "round_mid_t {sign, sub, tiny, exp, s}:\n41 bits, one register in each unit",
        size=FS_S - 0.9,
        color=MUTED,
        va="top",
    )
    d.cwire([(14.0, 21.6), (14.0, 20.4), (23.6, 20.4), (23.6, 4.8)])
    d.t(23.9, 6.2, "sub", size=FS_S - 0.5, color=CTRL, family=MONO, ha="left")
    # round_post
    incl = d.logic(26.0, 13.6, 18.0, 3.6, "inc = G · (S + LSB)\nq = s[25:2] + inc   (25 bits)")
    d.wire([(36.0, 21.6), (36.0, 17.2)])
    nx = d.logic(47.0, 13.6, 16.5, 3.6, "NX = G + S\nUF = NX · tiny  (subnormal)")
    d.wire([(57.25, 21.6), (57.25, 17.2)])
    cy = d.logic(26.0, 7.6, 18.0, 4.2, "q[24] = 1 (carry out of 1.11…1):\nq >> 1,  exp + 1")
    d.wire([incl.B(), cy.T()])
    of = d.logic(8.0, 7.6, 14.0, 4.2, "exp ≥ 255 ?\n→ ±∞,  OF + NX")
    d.wire([(6.4, 21.6), (6.4, 9.7), of.L()])
    d.wire([cy.L(), of.R()])
    pk = d.box(
        14.0,
        0.6,
        42.0,
        4.2,
        "pack",
        sub=(
            "{flags[4:0], sign, exp[7:0], q[22:0]};  a subnormal packs exp = 0 and lets a carry\nturn it into the "
            "smallest normal number"
        ),
        size=FS_S + 0.4,
        subsize=FS_S - 0.6,
    )
    d.wire([of.B(), (15.0, 4.8)])
    d.wire([cy.B(), (35.0, 4.8)])
    d.wire([nx.B(), (55.25, 4.8)])
    d.wire([(4.0, 21.6), (4.0, 2.7), pk.L()])
    io(d, 4.5, 12.0, "sign", ha="left", va="center")
    return d


# =====================================================================
# The overall design
# =====================================================================
@figure("overview")
def fig_overview():
    d = Diagram(90, 58, header=False)
    # ---- host ----
    d.region(0.5, 0.5, 22.6, 57.0, "Laptop: host software", sub="sw/mathaccel, native/rust")
    hx, hw = 1.6, 20.4
    h1 = d.box(
        hx,
        45.0,
        hw,
        8.4,
        "mathaccel chat  (agent/)",
        sub=(
            "words → one explicit operation\nintent: MiniLM-L6 encoder + LR head\noperands: fixed rules, nothing "
            "invented\nasks before running when unsure"
        ),
    )
    h2 = d.box(
        hx,
        35.4,
        hw,
        7.0,
        "calc.py,  compiler/",
        sub="SymPy → EVU bytecode\nquadrature tables, descriptor image\nintegrals, grad, div, curl, roots",
    )
    h3 = d.box(
        hx,
        26.4,
        hw,
        6.6,
        "driver/device.py",
        sub="PING, WRITE_MEM, READ_MEM, RUN,\nSTATUS; retries; an EVU RUN\nis sent once, never resent",
    )
    h4 = d.box(hx, 18.6, hw, 5.6, "framing", sub="CRC-16 + COBS\noptimized Python, or Rust via PyO3")
    h5 = d.box(hx, 11.0, hw, 5.4, "transport", sub="serial COM port, UDP socket,\nor the Python model (udpsim)")
    d.box(
        hx,
        1.6,
        hw,
        7.6,
        "reference models (tests)",
        sub=(
            "fp32ref (exact rational), fp_ref.c,\ncordic_model, evu_model, evu_ref.c,\nmodel.py cycle counts, "
            "mpmath ULP"
        ),
        ls=(0, (3, 2)),
        fill=WHITE,
        ec=MUTED,
    )
    d.wire([h1.B(0.5), h2.T(0.5)])
    d.wlabel(12.4, 43.7, "calculus request", ha="left", va="center", size=FS_S - 0.6)
    d.wire([h2.B(0.5), h3.T(0.5)])
    d.wire([h1.R(0.5), (22.5, 49.2), (22.5, 29.7), h3.R(0.5)])
    d.t(21.7, 39.0, "one FPU op", size=FS_S - 1.1, rot=90, ha="center", auto=[(0.1, 0), (-0.1, 0), (0.25, 0)])
    d.wire([h3.B(), h4.T()])
    d.wire([h4.B(), h5.T()])

    # ---- board ----
    d.region(24.6, 0.5, 64.9, 57.0, "Nexys A7-100T board")
    bx, bw = 25.6, 8.4
    btn = d.box(bx, 49.6, bw, 3.4, "CPU_RESETN", size=FS_S, weight="normal", ls=(0, (3, 2)))
    osc = d.box(bx, 44.4, bw, 3.6, "100 MHz osc.", size=FS_S, weight="normal", ls=(0, (3, 2)))
    ftdi = d.box(bx, 32.0, bw, 8.4, "FTDI", sub="USB–UART\nbridge\n2 Mbaud", ls=(0, (3, 2)), size=FS_S + 0.4)
    phy = d.box(
        bx,
        13.0,
        bw,
        14.0,
        "LAN8720A",
        sub="Ethernet PHY\n100BASE-TX\n\nRMII, its 50 MHz\nREFCLK comes\nfrom the FPGA",
        ls=(0, (3, 2)),
        size=FS_S + 0.4,
    )
    d.box(bx, 2.0, bw, 4.0, "LED[15:0]", size=FS_S, weight="normal", ls=(0, (3, 2)))
    d.wire([(h5.x2, 14.8), (23.8, 14.8), (23.8, 36.2), ftdi.L(0.5)], start=True)
    d.wire([(h5.x2, 12.4), (24.3, 12.4), (24.3, 17.0), (bx, 17.0)], start=True)
    d.t(23.4, 26.0, "USB", size=FS_S - 0.8, rot=90, bg=WHITE)

    # ---- FPGA ----
    d.region(35.2, 1.0, 54.0, 54.6, "XC7A100T FPGA:  nexys_top", fill=None, loc="tr")
    mmcm = d.box(
        36.4,
        45.6,
        15.4,
        7.6,
        "MMCM + BUFGs",
        sub="clk 100 MHz,  clk_rmii 50 MHz,\nclk_ref 50 MHz shifted 321.75°\n→ ODDR → ETH_REFCLK",
    )
    rsts = d.box(
        53.0,
        45.6,
        10.6,
        7.6,
        "reset sync",
        sub="CPU_RESETN and\nMMCM locked;\n3 flops: assert at\nonce, release on clk",
    )
    d.box(
        64.6,
        45.6,
        10.0,
        7.6,
        "PHY reset",
        sub="ETH_RSTN low for\n2¹⁷ clocks (1.3 ms)\nafter lock; reset\nbutton leaves it",
    )
    d.box(
        75.6,
        45.6,
        12.6,
        7.6,
        "LED status",
        sub="heartbeat, busy,\nlink errors, Ethernet\nframes, stuck-path\ndebug latches",
    )
    d.wire([osc.R(0.5), (mmcm.x, 46.2)])
    d.wire([btn.R(0.5), (35.8, 51.3), (35.8, 54.3), (rsts.cx, 54.3), rsts.T()])
    d.wire([mmcm.B(0.07), (37.5, 44.9), (34.9, 44.9), (34.9, 28.6), (29.8, 28.6), phy.T(0.5)], hops=[])
    d.t(34.5, 30.6, "ETH_REFCLK", size=FS_S - 1.0, rot=90, ha="center", bg=WHITE, family=MONO)

    # ---- accel_core ----
    d.region(36.4, 2.0, 52.0, 42.4, "accel_core", sub="everything here runs on clk, 100 MHz, except the RMII shifters")
    ser = d.box(38.0, 30.4, 12.6, 9.6, "serial link", sub="uart_rx, uart_tx\ncobs_decoder\nframe_rx")
    eth = d.box(
        38.0,
        12.4,
        12.6,
        15.8,
        "Ethernet / UDP",
        sub=(
            "eth_stack:\nrmii_rx, rmii_tx (50 MHz)\neth_rx, eth_tx,\nreplay engine\nARP, ICMP echo, UDP\n\n"
            "cobs_decoder\nframe_rx"
        ),
    )
    d.wire([ftdi.R(0.5), ser.L(0.6)], start=True, hops=[(34.9, 36.2)])
    d.t(29.8, 11.6, "Ethernet cable\nUDP port 50000\n192.168.10.1 → .2", size=FS_S - 1.0, va="top", color=MUTED)
    d.wire([phy.R(0.5), (eth.x, 20.0)], start=True, hops=[(37.2, 20.0)])
    ins, out, sel = d.mux(52.6, 22.6, 2.4, 13.6, labels=("U", "E"))
    d.wire([(ser.x2, ins[0][1]), ins[0]])
    d.wire([(eth.x2, ins[1][1]), ins[1]])
    d.cwire([(sel[0], 20.6), sel])
    d.t(53.8, 20.1, "src: UDP wins a tie", size=FS_S - 0.9, color=CTRL, va="top")
    cmd = d.box(
        57.2,
        21.6,
        11.4,
        15.6,
        "cmd_proc",
        sub=(
            "11-state FSM\nPING, WRITE_MEM,\nREAD_MEM, RUN,\nSTATUS\n\nchecks lengths and\naddresses before\nit "
            "writes anything"
        ),
    )
    d.wire([out, (cmd.x, out[1])])
    rep = d.box(
        38.0,
        3.4,
        30.6,
        6.8,
        "reply path",
        sub=(
            "tx_buf (1 KiB) → frame_tx → stream_reg → cobs_encoder\n→ reply route, a 4-entry FIFO of sources → "
            "uart_tx or eth_tx"
        ),
    )
    d.wire([cmd.B(0.5), (cmd.cx, rep.y2)])
    d.wire([rep.T(0.2), (44.1, eth.y)])
    d.wire([(rep.x, 6.8), (37.2, 6.8), (37.2, 31.6), (ser.x, 31.6)])
    mem = d.mem(
        71.2, 36.2, 16.4, 6.8, "scratch_mem", sub="64 Ki × 32 = 256 KiB block RAM\nport A read/write, port B write"
    )
    d.wire([cmd.R(0.88), (70.0, 35.3), (70.0, 39.6), mem.L(0.5)], start=True)
    d.wlabel(70.2, 40.0, "A", size=FS_S - 0.6, ha="left")
    kr = d.region(70.4, 3.0, 17.6, 31.0, "kernel_engine", ls="-", lw=0.8)
    arr = d.box(72.0, 24.0, 15.0, 6.4, "array kernels", sub="NOP, FILL, FPU over arrays\nfour clocks per element")
    evu = d.box(
        72.0,
        15.4,
        15.0,
        7.0,
        "evu_core",
        sub="31 contexts run one bytecode\nprogram per grid point\nfp_accum: 320-bit exact sum",
    )
    fpu = d.box(
        72.0,
        4.0,
        15.0,
        8.6,
        "fpu",
        sub=(
            "fp_addsub, fp_mul, fp_misc: 6 clk\nfp_divsqrt: 26 clk, 32 queue\nfp_cordic: 52 clk, 64 FIFO\none "
            "request port, one result port"
        ),
    )
    d.wire([(cmd.x2, 28.6), (kr.x, 28.6)])
    d.wire([(kr.x, 25.2), (cmd.x2, 25.2)])
    d.t(69.6, 29.0, "start", size=FS_S - 1.4, va="bottom", auto=[(0, 0.3), (-0.2, 0.3)])
    d.t(69.6, 24.8, "done", size=FS_S - 1.4, va="top", auto=[(0, -0.3), (-0.2, -0.3)])
    d.wire([(76.0, kr.y2), (76.0, mem.y)], start=True)
    d.wire([(84.0, kr.y2), (84.0, mem.y)])
    d.wlabel(76.3, 35.0, "A", size=FS_S - 0.6, ha="left", va="center")
    d.wlabel(84.3, 35.0, "B", size=FS_S - 0.6, ha="left", va="center")
    d.wire([arr.L(0.5), (71.3, 26.8), (71.3, 8.7), fpu.L(0.5)], start=True)
    d.wire([evu.B(0.5), fpu.T(0.5)], start=True)
    return d


# =====================================================================
# nexys_top: clocks, resets, pins, LEDs
# =====================================================================
@figure("nexys_top")
def fig_nexys_top():
    d = Diagram(65, 50, crumb="nexys_top\nhw/rtl/top/nexys_top.sv", hl={"clk"})
    # pins on the left
    p_clk = d.pin(6.6, 44.6, "CLK100MHZ")
    p_rst = d.pin(6.6, 30.4, "CPU_RESETN")
    p_urx = d.pin(6.6, 19.0, "UART_TXD_IN")
    p_erx = d.pin(6.6, 13.0, "ETH_RXD[1:0],\nCRSDV, RXERR")
    # MMCM
    mm = d.box(
        10.4,
        34.8,
        14.0,
        13.2,
        "MMCME2_BASE",
        sub=(
            "CLKIN1 100 MHz\nVCO = 100 × 10\n= 1000 MHz\n\nCLKOUT0 ÷ 10 → 100\nCLKOUT1 ÷ 20 → 50\nCLKOUT2 ÷ 20 → "
            "50,\nphase 321.75°"
        ),
        size=FS_S + 0.3,
    )
    d.wire([p_clk, (mm.x, 44.6)])
    # BUFGs
    ys = {"clk": 45.4, "clk_rmii": 41.4, "clk_ref": 37.4}
    outs = {}
    for name, y in ys.items():
        i, o = d.buffer(27.4, y, label="BUFG")
        d.wire([(mm.x2, y), i])
        outs[name] = o
    for name, y in ys.items():
        d.t(30.2, y + 0.5, name, size=FS_S - 0.3, ha="left", va="bottom", family=MONO)
    # feedback loop
    i, o = d.buffer(15.4, 49.2, w=1.6, h=1.4)
    d.wire([(mm.x2 - 2.0, mm.y2), (mm.x2 - 2.0, 49.2), (17.0, 49.2)], arrow=False)
    d.wire([(15.4, 49.2), (12.6, 49.2), (12.6, mm.y2)])
    d.t(23.2, 49.2, "feedback: CLKFBOUT → BUFG → CLKFBIN", size=FS_S - 1.0, color=MUTED, ha="left")
    # ODDR to ETH_REFCLK
    oddr = d.box(44.0, 35.4, 6.4, 4.6, "ODDR", sub="D1 = 1\nD2 = 0", size=FS_S + 0.2, subsize=FS_S - 0.8)
    d.wire([outs["clk_ref"], (oddr.x, 37.4)])
    p_ref = d.pin(58.6, 37.7, "ETH_REFCLK", side="r")
    d.wire([oddr.R(0.5), p_ref])
    d.t(54.4, 38.6, "copies its clock to the pin", size=FS_S - 1.0, color=MUTED, va="bottom")
    # reset synchronizer
    a_hi, a_lo, a_o = d.andgate(10.4, 28.4, 2.8, 2.8)
    d.wire([p_rst, a_hi])
    d.wire([mm.B(0.3), (14.6, 33.4), (8.8, 33.4), (8.8, a_lo[1]), a_lo], dots=[(14.6, 33.4)])
    d.t(15.0, 34.0, "locked", size=FS_S - 0.7, family=MONO, ha="left", va="bottom")
    regs = []
    for k in range(3):
        r = d.reg(16.8 + k * 5.0, 28.0, 3.6, 3.6, f"rst_\nsync[{k}]", size=FS_S - 1.3)
        regs.append(r)
    d.wire([a_o, regs[0].L(0.5)])
    for k in range(2):
        d.wire([regs[k].R(0.5), regs[k + 1].L(0.5)])
    d.cwire([(15.4, a_o[1]), (15.4, 27.3), (regs[2].cx, 27.3)], arrow=False, dots=[(15.4, a_o[1])])
    for r in regs:
        d.cwire([(r.cx, 27.3), (r.cx, 27.9)], arrow=False)
    d.t(22.0, 26.8, "async clear when arst_n = 0", size=FS_S - 1.1, color=CTRL, va="top")
    # PHY reset counter
    pc = d.reg(16.8, 20.0, 13.6, 4.2, "phy_cnt  (18 bits)\ncounts up until bit 17 = 1", size=FS_S - 0.8)
    d.cwire([(14.6, 33.4), (14.6, 22.1), pc.L(0.5)], arrow=True)
    d.t(14.2, 22.0, "clear\nwhen !locked", size=FS_S - 1.3, color=CTRL, ha="right")
    p_rstn = d.pin(58.6, 32.4, "ETH_RSTN", side="r")
    d.wire([pc.R(0.5), (33.0, 22.1), (33.0, 32.4), p_rstn])
    d.t(32.6, 25.6, "bit 17", size=FS_S - 0.9, family=MONO, ha="right", auto=[(0, 0.8), (0, -0.6)])
    d.pin(58.6, 34.8, "ETH_MDC = 0", side="r")
    # accel_core
    core = d.box(36.0, 3.0, 15.4, 22.6, "accel_core", sub="", size=FS + 0.4)
    d.wire([outs["clk"], (38.0, 45.4), (38.0, core.y2)])
    d.wire([outs["clk_rmii"], (40.4, 41.4), (40.4, core.y2)], hops=[(38.0, 41.4)])
    d.t(37.6, 27.0, "clk", size=FS_S - 0.6, family=MONO, ha="right")
    d.t(40.8, 27.0, "clk_rmii", size=FS_S - 0.6, family=MONO, ha="left")
    d.wire([regs[2].R(0.5), (34.4, 29.8), (34.4, 23.2), (core.x, 23.2)], hops=[(33.0, 29.8)])
    d.t(31.4, 30.2, "rst", size=FS_S - 0.6, family=MONO, va="bottom")
    d.wire([p_urx, (core.x, 19.0)])
    d.wire([p_erx, (core.x, 13.0)])
    p_utx = d.pin(58.6, 22.4, "UART_RXD_OUT", side="r")
    p_etx = d.pin(58.6, 18.4, "ETH_TXD[1:0],\nETH_TXEN", side="r")
    d.wire([core.R(0.858), p_utx])
    d.wire([core.R(0.681), p_etx])
    # LEDs
    led = d.box(53.0, 3.0, 5.0, 10.6, "LED\nlogic", size=FS_S - 0.2)
    d.wire([(core.x2, 9.9), (led.x, 9.9)])
    d.t(core.x2 - 0.4, 9.2, "busy, err, eth_*", size=FS_S - 1.3, ha="right", va="top")
    p_led = d.pin(58.6, 8.3, "LED[15:0]", side="r")
    d.wire([led.R(0.5), p_led])
    d.t(55.5, 2.4, "22-bit stretchers, 26-bit heartbeat", size=FS_S - 1.2, color=MUTED, va="top")
    return d


# =====================================================================
# accel_core: the command path
# =====================================================================
@figure("accel_core")
def fig_accel_core():
    d = Diagram(
        90, 56, crumb="nexys_top › accel_core\nhw/rtl/top/accel_core.sv", hl={"link", "eth", "cmd", "mem", "kern"}
    )
    # ---- inputs, outputs ----
    io(d, 0.5, 46.6, "uart_rx_i", ha="left", va="bottom")
    io(d, 0.5, 27.6, "rmii_rxd,\ncrs_dv,\nrx_er", ha="left", va="bottom", size=FS_S - 1.0)
    io(d, 0.5, 18.9, "rmii_txd,\ntx_en", ha="left", va="top", size=FS_S - 1.0)
    io(d, 0.5, 5.2, "uart_tx_o", ha="left", va="top")
    urx = d.box(5.6, 43.4, 8.0, 5.4, "uart_rx", sub="50 clk per bit\n2-flop sync", size=FS_S + 0.4, subsize=FS_S - 0.9)
    eth = d.box(
        5.6,
        14.6,
        8.0,
        19.8,
        "eth_stack",
        sub="rmii_rx\neth_rx\nreplay\n\n\n\neth_tx\nrmii_tx",
        size=FS_S + 0.4,
        subsize=FS_S - 0.8,
    )
    utx = d.box(5.6, 3.0, 8.0, 5.4, "uart_tx", size=FS_S + 0.4)
    d.wire([(0.5, 46.1), urx.L(0.5)])
    d.wire([(0.5, 27.0), (eth.x, 27.0)])
    d.wire([(eth.x, 19.4), (0.5, 19.4)])
    d.wire([utx.L(0.5), (0.5, 5.7)])
    # ---- receive paths ----
    cdu = d.box(16.6, 43.4, 8.6, 5.4, "cobs_decoder", size=FS_S + 0.2)
    cde = d.box(16.6, 28.4, 8.6, 5.4, "cobs_decoder", size=FS_S + 0.2)
    fru = d.box(
        28.2,
        42.4,
        9.6,
        7.4,
        "frame_rx",
        sub="2 KiB buffer\nlength, CRC-16\nholds while busy",
        size=FS_S + 0.4,
        subsize=FS_S - 0.9,
    )
    fre = d.box(
        28.2,
        27.4,
        9.6,
        7.4,
        "frame_rx",
        sub="2 KiB buffer\nlength, CRC-16\nholds while busy",
        size=FS_S + 0.4,
        subsize=FS_S - 0.9,
    )
    d.wire([urx.R(0.5), cdu.L(0.5)], bus=8, bus_t=0.45)
    d.wire([(eth.x2, 31.1), cde.L(0.5)], bus=8, bus_t=0.45)
    d.wire([cdu.R(0.5), fru.L(0.5)])
    d.wire([cde.R(0.5), fre.L(0.5)])
    d.t(26.7, 46.6, "byte,\nend, err", size=FS_S - 1.4, va="bottom")
    # ---- arbiter ----
    ins, out, sel = d.mux(40.6, 32.4, 2.6, 14.0, labels=("U", "E"))
    d.wire([(fru.x2, ins[0][1]), ins[0]], hops=[(39.0, ins[0][1])])
    d.wire([(fre.x2, ins[1][1]), ins[1]])
    srcr = d.reg(sel[0] - 2.0, 26.0, 4.0, 3.0, "src", size=FS_S - 0.4)
    d.cwire([(srcr.cx, srcr.y2), sel])
    d.t(sel[0] + 0.5, 30.6, "header: e_valid\npayload: src", size=FS_S - 1.4, color=CTRL, ha="left", va="bottom")
    cmd = d.box(46.6, 30.0, 12.0, 18.6, "cmd_proc", sub="IDLE → CHECK → LOAD\n→ EXEC → …\n→ COPY → SEND", size=FS + 0.2)
    d.wire([out, (cmd.x, out[1])])
    # receive-buffer read port, shared
    d.wire([cmd.L(0.94), (45.0, 47.5), (45.0, 51.6), (33.0, 51.6), fru.T(0.5)])
    d.wire([(39.0, 51.6), (39.0, 36.6), (33.0, 36.6), fre.T(0.5)], dots=[(39.0, 51.6)])
    d.t(45.4, 51.9, "rb_addr (11)", size=FS_S - 0.9, ha="right", va="bottom", family=MONO)
    # ---- transmit buffer and reply path ----
    txb = d.mem(46.6, 21.6, 12.0, 5.0, "tx_buf", sub="1 KiB (2¹⁰ × 8)", size=FS_S + 0.4)
    d.wire([cmd.B(0.5), (52.6, txb.y2)])
    d.t(53.0, 28.3, "tb_we, addr, data", size=FS_S - 1.1, ha="left", family=MONO)
    ftx = d.box(
        46.6,
        10.0,
        12.0,
        7.6,
        "frame_tx",
        sub="op | 0x80, tag,\nlen (LE), payload,\nCRC-16 (LE)",
        size=FS_S + 0.4,
        subsize=FS_S - 0.8,
    )
    d.wire([txb.B(0.5), ftx.T(0.5)])
    d.cwire([(cmd.x2, 31.0), (59.6, 31.0), (59.6, 15.6), (ftx.x2, 15.6)])
    d.t(59.2, 19.0, "tx_start, op, tag, len", size=FS_S - 1.3, color=CTRL, ha="right")
    srg = d.box(38.4, 11.4, 6.4, 4.8, "stream_\nreg", size=FS_S - 0.2, weight="normal", fill=REG)
    enc = d.box(26.4, 10.6, 9.6, 6.4, "cobs_encoder", sub="254-byte\nblock buffer", size=FS_S + 0.2, subsize=FS_S - 0.9)
    rte = d.box(
        16.0,
        9.6,
        8.0,
        8.4,
        "reply\nroute",
        sub="4-entry\nFIFO of src,\npop at 0x00",
        size=FS_S + 0.2,
        subsize=FS_S - 1.0,
    )
    d.wire([ftx.L(0.5), srg.R(0.5)])
    d.wire([srg.L(0.5), enc.R(0.5)])
    d.wire([enc.L(0.5), rte.R(0.5)])
    d.t(45.6, 14.4, "9", size=FS_S - 1.2)
    d.wire([rte.L(0.25), (14.6, 11.7), (14.6, 5.7), utx.R(0.5)])
    d.wire([rte.L(0.75), (14.6, 15.9), (14.6, 19.4), (eth.x2, 19.4)])
    d.cwire([(srcr.cx, srcr.y), (srcr.cx, 22.6), (20.0, 22.6), rte.T(0.5)])
    d.cwire([(17.2, rte.y2), (17.2, 24.4), (eth.x2, 24.4)])
    d.t(17.6, 24.8, "core_idle", size=FS_S - 1.2, color=CTRL, family=MONO, ha="left", va="bottom")
    d.t(30.0, 23.0, "src pushed on tx_start", size=FS_S - 1.1, color=CTRL, va="bottom")
    # ---- scratchpad and kernel engine ----
    mem = d.mem(
        66.0,
        37.0,
        22.0,
        11.0,
        "scratch_mem",
        sub=(
            "65,536 × 32 = 256 KiB block RAM\nport A: read/write, registered read\nport B: write only\n(no reset: "
            "contents survive rst)"
        ),
        size=FS + 0.2,
    )
    ins2, out2, sel2 = d.mux(62.2, 37.6, 2.4, 8.8, labels=("0", "1"))
    d.wire([cmd.R(0.75), (61.0, 43.95), (61.0, ins2[0][1]), ins2[0]])
    d.wire([out2, (mem.x, out2[1])])
    d.cwire([(sel2[0], 35.6), sel2])
    d.t(sel2[0] + 0.4, 35.2, "k_busy", size=FS_S - 1.0, color=CTRL, family=MONO, ha="left", va="top")
    d.wire([(mem.x, 46.6), (59.0, 46.6)])
    d.t(60.3, 47.0, "m_rdata", size=FS_S - 1.0, family=MONO, va="bottom")
    kr = d.region(62.0, 3.0, 26.0, 29.4, "kernel_engine", ls="-", lw=0.8)
    d.wire([(65.0, kr.y2), (65.0, 34.6), (61.4, 34.6), (61.4, ins2[1][1]), ins2[1]])
    d.wire([(84.0, kr.y2), (84.0, mem.y)])
    d.t(65.4, 33.4, "port A", size=FS_S - 1.0, ha="left")
    d.t(84.4, 34.6, "port B", size=FS_S - 1.0, ha="left")
    d.cwire([(cmd.x2, 33.0), (61.2, 33.0), (61.2, 29.6), (kr.x, 29.6)])
    d.cwire([(kr.x, 27.6), (60.6, 27.6), (60.6, 32.0), (cmd.x2, 32.0)])
    d.t(62.6, 28.6, "start → / ← done, cycles,\naux, status", size=FS_S - 1.3, color=CTRL, ha="left", va="center")
    d.box(63.6, 18.6, 11.4, 7.6, "array FSM", sub="NOP, FILL,\nFPU arrays", size=FS_S + 0.2)
    d.box(76.2, 18.6, 10.8, 7.6, "evu_core", sub="+ fp_accum", size=FS_S + 0.2)
    d.box(63.6, 4.4, 23.4, 11.2, "fpu", sub="5 units, tagged results", size=FS_S + 0.4)
    d.wire([(69.3, 18.6), (69.3, 15.6)], start=True)
    d.wire([(81.6, 18.6), (81.6, 15.6)], start=True)
    d.t(75.4, 17.0, "FPU muxed by in_evu", size=FS_S - 1.1, color=MUTED)
    return d


# =====================================================================
# Serial link and packet framing
# =====================================================================
@figure("link_layer")
def fig_link_layer():
    d = Diagram(65, 60, crumb="nexys_top › accel_core › serial link and framing\nhw/rtl/io/*.sv", hl={"link"})
    d.t(
        0.4,
        59.3,
        "(a) Receive: one byte per valid pulse, then one checked frame",
        size=FS_S + 0.6,
        ha="left",
        weight="bold",
    )
    io(d, 0.6, 52.6, "rx", ha="left")
    urx = d.box(
        2.4,
        39.4,
        12.4,
        15.6,
        "uart_rx",
        sub=(
            "2-flop synchronizer\n\nSTART: wait half a bit,\nrecheck the line\n\nDATA: sample every\n50 clocks, "
            "LSB first\n\nSTOP must be 1,\nelse drop the byte"
        ),
        subsize=FS_S - 0.9,
    )
    dec = d.box(
        17.4,
        39.4,
        12.4,
        15.6,
        "cobs_decoder",
        sub=(
            "code byte k: k − 1\ndata bytes follow\n\nshort block (k < 255):\nemit the implied 0\nwhen the next "
            "code\narrives\n\n0x00: frame_end;\nunfinished block → err"
        ),
        subsize=FS_S - 0.9,
    )
    d.wire([(0.6, 52.0), (urx.x, 52.0)])
    d.wire([urx.R(0.5), dec.L(0.5)], bus=8, bus_t=0.5)
    # frame_rx with its insides
    fr = d.region(32.4, 39.4, 22.6, 15.6, "frame_rx", ls="-", lw=0.8, size=FS)
    buf = d.mem(33.6, 45.0, 8.6, 4.4, "buffer", sub="2 KiB, raw\nframe bytes", size=FS_S, subsize=FS_S - 1.1)
    d.reg(43.6, 46.0, 10.2, 3.4, "op, tag, len\n(bytes 0–3)", size=FS_S - 1.0)
    d.logic(43.6, 41.0, 10.2, 3.8, "CRC-16 CCITT,\ninit FFFF; b1, b2\ndelay its own field", size=FS_S - 1.2)
    chk = d.logic(33.6, 40.2, 8.6, 4.0, "at 0x00: n = len + 6,\nlen ≤ 1024, CRC\nmatches; else count", size=FS_S - 1.4)
    d.wire([dec.R(0.5), buf.L(0.5)], arrow=True)
    d.t(31.0, 47.6, "byte", size=FS_S - 1.2, va="bottom", auto=[(-0.4, 0.2), (0, -1.4)])
    d.cwire([chk.B(0.5), (37.9, 39.9), (58.0, 39.9)])
    d.t(58.4, 39.9, "frame_valid\n(one clock)", size=FS_S - 1.0, color=CTRL, ha="left")
    d.wire([(fr.x2, 49.7), (58.0, 49.7)])
    d.t(58.4, 49.7, "op, tag, len\nrb_data", size=FS_S - 1.0, ha="left")
    d.wire([(58.0, 53.4), (fr.x2, 53.4)], color=CTRL)
    d.t(58.4, 53.4, "hold (busy):\ndrop the frame", size=FS_S - 1.0, color=CTRL, ha="left")

    # ---- transmit ----
    d.t(0.4, 36.6, "(b) Transmit: ready/valid on every byte", size=FS_S + 0.6, ha="left", weight="bold")
    ftx = d.box(
        2.4,
        18.8,
        16.6,
        15.4,
        "frame_tx",
        sub=(
            "idx steps on each handshake:\n\n0  op | 0x80\n1  tag\n2, 3  len, low byte first\n4 …  payload from "
            "tx_buf\nlast 2  CRC-16, low first\n\nCRC accumulates as\nbytes leave"
        ),
        subsize=FS_S - 0.9,
    )
    srg = d.box(
        21.6, 23.8, 7.2, 6.4, "stream_\nreg", sub="1 entry\n+ last bit", fill=REG, size=FS_S + 0.2, subsize=FS_S - 1.1
    )
    enc = d.box(
        31.4,
        18.8,
        15.4,
        15.4,
        "cobs_encoder",
        sub=(
            "blk[254] gathers\nnonzero bytes\n\na 0 byte, 254 bytes or\nthe last byte closes\nthe block: send\n"
            "code = cnt + 1, then\nblk[0 … cnt−1]\n\nafter the last: 0x00"
        ),
        subsize=FS_S - 0.9,
    )
    utx = d.box(
        49.4,
        18.8,
        13.0,
        15.4,
        "uart_tx",
        sub=(
            "ready only when idle\n\nshift out: start 0,\n8 data bits LSB first,\nstop 1\n\n50 clocks per bit\n(2 "
            "Mbaud)"
        ),
        subsize=FS_S - 0.9,
    )
    d.wire([ftx.R(0.55), srg.L(0.55)])
    d.wire([srg.R(0.55), enc.L(0.55)])
    d.wire([enc.R(0.55), utx.L(0.55)], bus=8, bus_t=0.5)
    d.cwire([(srg.x, 25.8), (ftx.x2, 25.8)])
    d.cwire([(enc.x, 25.8), (srg.x2, 25.8)])
    d.cwire([(utx.x, 25.8), (enc.x2, 25.8)])
    d.t(20.3, 25.3, "ready", size=FS_S - 1.4, color=CTRL, va="top")
    d.wire([utx.R(0.5), (64.6, 26.5)])
    io(d, 64.6, 27.0, "tx", ha="right")
    d.wire([(10.7, 36.0), ftx.T(0.5)])
    d.t(
        11.2,
        35.4,
        "start, op, tag, len  (from cmd_proc);  rd_addr → tx_buf",
        size=FS_S - 1.1,
        ha="left",
        va="center",
        color=CTRL,
    )

    # ---- (c) one UART character ----
    d.t(
        0.4,
        14.6,
        "(c) One character on the wire, 2 Mbaud = 500 ns per bit = 50 clocks",
        size=FS_S + 0.6,
        ha="left",
        weight="bold",
    )
    P = 4.6
    lv = [1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 1, 1]
    d.bit_wave(10.0, 6.0, P, lv, hgt=2.2, label="tx line")
    names = ["idle", "start", "d0", "d1", "d2", "d3", "d4", "d5", "d6", "d7", "stop", "idle"]
    for k, n in enumerate(names):
        d.t(10.0 + (k + 0.5) * P, 9.6, n, size=FS_S - 0.9, color=MUTED)
    for k in range(2, 10):
        d.ax.plot([10.0 + (k + 0.5) * P] * 2, [3.6, 5.2], color=CTRL, lw=0.6)
    d.t(10.0 + 6 * P, 2.6, "uart_rx samples each data bit at its centre (blue ticks)", size=FS_S - 0.9, color=CTRL)
    return d


@figure("packets")
def fig_packets():
    d = Diagram(
        65,
        58,
        crumb="spec/accel.toml, docs/protocol.md; frame_rx, frame_tx, eth_rx, eth_tx\n"
        "the same frames travel over both links",
        hl={"link", "eth"},
    )
    U1 = 2.5  # units per byte in (a)
    d.t(0.4, 57.2, "(a) Command frame, before COBS (little-endian fields)", size=FS_S + 0.6, ha="left", weight="bold")
    d.fields(
        3.0,
        50.0,
        0,
        3.4,
        [
            ("op", U1 * 1.6, "0", SHADE),
            ("tag", U1 * 1.6, "1", SHADE),
            ("len", U1 * 2.4, "2–3", SHADE),
            ("payload, 0 … 1024 bytes", 30.0, "4 …", None),
            ("CRC-16", U1 * 3.2, "last 2", MEM),
        ],
    )
    d.t(
        3.0,
        48.9,
        "CRC-16/CCITT-FALSE (poly 0x1021, init FFFF) covers op … payload. A reply sets bit 7 of op, echoes the tag,\n"
        "and its payload starts with a status byte: 0 OK, 1 BAD_OP, 2 BAD_LEN, 3 BAD_ADDR, 5 BAD_KERNEL, 6 BAD_ARG.",
        size=FS_S - 0.8,
        ha="left",
        va="top",
        color=MUTED,
    )

    d.t(
        0.4,
        43.4,
        "(b) On the UART: COBS removes every 0x00, then one 0x00 ends the frame",
        size=FS_S + 0.6,
        ha="left",
        weight="bold",
    )
    d.fields(
        3.0,
        37.4,
        0,
        3.0,
        [
            ("code", 3.6, None, SHADE),
            ("up to 254 nonzero bytes", 18.0, None, None),
            ("code", 3.6, None, SHADE),
            ("…", 6.0, None, None),
            ("code", 3.6, None, SHADE),
            ("bytes", 7.0, None, None),
            ("00", 3.0, None, MEM),
        ],
    )
    d.t(
        3.0,
        36.6,
        "code = number of data bytes + 1; a block shorter than 254 stands for a zero after it",
        size=FS_S - 0.8,
        ha="left",
        va="top",
        color=MUTED,
    )

    d.t(
        0.4,
        32.0,
        "(c) Over Ethernet: the same COBS bytes are the payload of one UDP datagram (byte offsets after the SFD)",
        size=FS_S + 0.6,
        ha="left",
        weight="bold",
    )
    d.fields(
        1.0,
        24.4,
        0,
        3.6,
        [
            ("preamble\n7 × 55, D5", 6.4, None, SHADE),
            ("dst MAC", 5.6, "0–5", None),
            ("src MAC", 5.6, "6–11", None),
            ("type\n0800", 4.0, "12–13", None),
            ("IPv4 header\n45 … TTL 64, proto 17", 12.2, "14–33", None),
            ("UDP ports,\nlen, csum", 7.6, "34–41", None),
            ("COBS frames …", 9.2, "42 …", MEM),
            ("pad\n→ 60", 3.6, None, None),
            ("FCS\nCRC-32", 5.2, "last 4", SHADE),
        ],
    )
    d.t(
        1.0,
        23.5,
        "board 192.168.10.2, MAC 02:4D:41:43:43:01, UDP port 50000; it also answers ARP and ICMP echo.\n"
        "Received: FCS and IPv4 header checksum checked, UDP checksum ignored. Sent: IPv4 and UDP checksums filled in.",
        size=FS_S - 0.8,
        ha="left",
        va="top",
        color=MUTED,
    )

    d.t(0.4, 17.4, "(d) RUN payloads (byte 0 picks the kernel)", size=FS_S + 0.6, ha="left", weight="bold")
    B = 1.7
    rows = [
        ("NOP", [("0", B * 1.6, None, SHADE)], "1 byte"),
        (
            "FILL",
            [
                ("1", B * 1.6, None, SHADE),
                ("base", B * 4, None, None),
                ("count", B * 4, None, None),
                ("value", B * 4, None, None),
            ],
            "13 bytes",
        ),
        (
            "FPU",
            [
                ("2", B * 1.6, None, SHADE),
                ("fop", B * 1.6, None, None),
                ("count", B * 4, None, None),
                ("a", B * 4, None, None),
                ("b", B * 4, None, None),
                ("r", B * 4, None, None),
                ("f", B * 4, None, None),
            ],
            "22 bytes: r[i], f[i] = fop(a[i], b[i])",
        ),
        (
            "EVU",
            [("3", B * 1.6, None, SHADE), ("descriptor address", B * 4 * 2.2, None, None)],
            "5 bytes: a 16-word descriptor in the scratchpad",
        ),
    ]
    y = 13.0
    for name, flds, note in rows:
        d.t(5.6, y + 1.1, name, size=FS_S, ha="right", weight="bold")
        xe = d.fields(6.4, y, 0, 2.2, flds, top_labels=False, size=FS_S - 0.7)
        d.t(xe + 0.8, y + 1.1, note, size=FS_S - 0.8, ha="left", color=MUTED)
        y -= 3.4
    return d


# =====================================================================
# eth_stack
# =====================================================================
@figure("eth_stack")
def fig_eth_stack():
    d = Diagram(
        90,
        54,
        crumb="nexys_top › accel_core › eth_stack (rmii_rx, eth_rx, replay, eth_tx, rmii_tx)\nhw/rtl/eth/*.sv",
        hl={"eth"},
    )
    # clock-domain backgrounds
    d.ax.add_patch(Rectangle((7.0, 1.0), 16.0, 52.0, fc="#f4f6fb", ec="none", zorder=0))
    d.t(15.0, 52.2, "clk_rmii, 50 MHz", size=FS_S, color=MUTED, weight="bold")
    d.t(56.0, 52.2, "clk, 100 MHz", size=FS_S, color=MUTED, weight="bold")
    d.ax.plot([23.0, 23.0], [1.0, 53.0], color=MUTED, lw=0.6, ls=(0, (4, 2)), zorder=1)
    d.t(
        23.4,
        2.2,
        "same MMCM, edges aligned:\nVivado times these paths,\nno synchronizer",
        size=FS_S - 1.3,
        color=MUTED,
        ha="left",
    )
    # pins
    io(d, 0.4, 40.6, "rmii_rxd[1:0]\ncrs_dv, rx_er", ha="left", va="bottom")
    io(d, 0.4, 13.6, "rmii_txd[1:0]\ntx_en", ha="left", va="top")
    rrx = d.box(
        8.0,
        33.0,
        14.0,
        12.4,
        "rmii_rx",
        sub=(
            "input flops in the IOBs\nfind preamble, SFD (…11)\n4 dibits → 1 byte, LSB first\nCRS_DV toggling at "
            "the\nend handled\nevent: byte, end, end+error"
        ),
        subsize=FS_S - 1.0,
    )
    rtx = d.box(
        8.0,
        8.0,
        14.0,
        12.4,
        "rmii_tx",
        sub=(
            "byte → 4 dibits\nTXD, TX_EN change on the\nfalling edge (PHY hold)\nnext byte taken as the\n4th "
            "dibit leaves\n≥ 48 clocks gap after"
        ),
        subsize=FS_S - 1.0,
    )
    d.wire([(0.4, 40.0), (rrx.x, 40.0)])
    d.wire([(rtx.x, 14.2), (0.4, 14.2)])
    # eth_rx
    d.region(25.6, 26.6, 30.8, 25.0, "eth_rx", ls="-", lw=0.8, size=FS)
    prs = d.logic(
        26.6,
        41.6,
        13.6,
        7.2,
        "parse fields by byte\nposition: MAC, type,\nARP body, IPv4,\nICMP, UDP header",
        size=FS_S - 1.0,
    )
    fcs = d.logic(
        26.6, 35.4, 13.6, 5.0, "CRC-32 (FCS) and\nIPv4 header checksum;\nruns < 64, > 1522 bytes", size=FS_S - 1.0
    )
    fmem = d.mem(
        42.0,
        39.4,
        13.4,
        9.4,
        "frame memory",
        sub="2 slots × 2 KiB\nblock RAM\nport A: replay\nport B: ping echo",
        size=FS_S + 0.2,
        subsize=FS_S - 1.0,
    )
    slt = d.reg(
        42.0,
        27.8,
        13.4,
        9.6,
        "slot table ×2\nkind: free, writing,\nUDP, ICMP;\nsrc MAC, IP, port,\nlen, ICMP csum;\nfirst_udp (oldest)",
        size=FS_S - 1.3,
    )
    arp = d.reg(26.6, 27.8, 13.6, 5.6, "ARP job:\nrequester MAC, IP\n(one waits at a time)", size=FS_S - 1.2)
    d.wire([(rrx.x2, 43.0), (prs.x, 43.0)])
    d.t(24.9, 42.6, "event", size=FS_S - 1.4, va="top", auto=[(0, 1.2)])
    d.wire([prs.R(0.6), (fmem.x, 45.9)])
    d.wire([prs.B(0.5), fcs.T(0.5)])
    d.wire([fcs.R(0.4), (41.0, 37.4), (41.0, 34.0), (slt.x, 34.0)])
    d.wire([fcs.B(0.5), arp.T(0.5)])
    # replay engine
    rep = d.box(
        60.0,
        34.6,
        14.6,
        16.0,
        "replay engine",
        sub=(
            "R_IDLE → R_ADDR → R_EMIT\n(one payload byte per\n2 clocks, from byte 42)\n→ R_GATE after each 0x00:\n"
            "wait 8 clocks, then for\ncore_idle and no reply\nwaiting\nadds a 0x00 if missing"
        ),
        subsize=FS_S - 1.1,
    )
    d.wire([(fmem.x2, 44.0), (rep.x, 44.0)])
    d.t(57.6, 44.4, "rd A", size=FS_S - 1.3, va="bottom")
    d.wire([(slt.x2, 35.4), (rep.x, 35.4)])
    d.cwire([(rep.cx, rep.y), (rep.cx, 31.0), (slt.x2 + 0.6, 31.0), (slt.x2 + 0.6, 30.4), (slt.x2, 30.4)])
    d.t(64.0, 30.6, "udp_free", size=FS_S - 1.2, color=CTRL, family=MONO, va="top")
    d.wire([rep.R(0.75), (89.6, 46.6)])
    d.t(
        89.6,
        47.1,
        "out_valid, out_data\n→ cobs_decoder, frame_rx",
        size=FS_S - 1.0,
        ha="right",
        va="bottom",
        family=MONO,
    )
    d.cwire([(89.6, 38.6), rep.R(0.25)])
    d.t(89.6, 38.1, "core_idle", size=FS_S - 1.0, ha="right", va="top", family=MONO, color=CTRL)
    ra = d.reg(77.2, 30.0, 11.4, 4.2, "reply address\nMAC, IP, port", size=FS_S - 1.1)
    d.wire([(rep.x2, 37.0), (76.2, 37.0), (76.2, 32.1), ra.L(0.5)])
    # eth_tx
    d.region(25.6, 3.0, 63.0, 20.6, "eth_tx", ls="-", lw=0.8, size=FS)
    job = d.logic(66.0, 15.2, 11.8, 6.0, "job select\nARP > ICMP > UDP", size=FS_S - 0.6)
    rb = d.mem(
        79.2,
        13.4,
        9.0,
        7.8,
        "reply\nbuffer",
        sub="2 KiB; payload\nchecksum summed\nas bytes arrive",
        size=FS_S + 0.2,
        subsize=FS_S - 1.3,
    )
    d.wire([(89.0, 26.4), (83.7, 26.4), (rb.cx, rb.y2)])
    d.t(89.6, 26.8, "in_valid,\nin_data", size=FS_S - 1.1, ha="right", va="bottom", family=MONO)
    d.wire([(ra.cx, ra.y), (ra.cx, 25.0), (73.0, 25.0), (73.0, job.y2)])
    d.wire([(arp.cx, arp.y), (arp.cx, 24.6), (69.0, 24.6), (69.0, job.y2)])
    d.t(46.0, 25.0, "ARP job, ICMP slot", size=FS_S - 1.2, va="bottom")
    hdrr = d.reg(
        50.4,
        13.4,
        13.0,
        7.8,
        "header [42 bytes]\nPREP: ~20 clocks,\nfills fields and adds\nIPv4 and UDP\nchecksums",
        size=FS_S - 1.2,
    )
    d.wire([job.L(0.5), (hdrr.x2, 18.2)])
    bmux = d.logic(
        36.0, 5.0, 12.0, 10.6, "byte_at(k):\npreamble,\nheader,\npayload,\nzero pad to 60,\nFCS", size=FS_S - 0.9
    )
    d.logic(50.4, 5.0, 13.0, 5.2, "CRC-32 over the\nframe bytes → FCS", size=FS_S - 1.0)
    d.wire([hdrr.L(0.5), (48.0, 17.3), (48.0, 12.0), (bmux.x2, 12.0)])
    d.wire([(rb.cx, rb.y), (rb.cx, 4.0), (49.0, 4.0), (49.0, 8.0), (bmux.x2, 8.0)])
    d.t(70.0, 4.4, "payload bytes", size=FS_S - 1.2, va="bottom")
    fsm = d.logic(26.6, 5.0, 8.4, 10.6, "IDLE\nPREP\nPRE\nDATA\nWAIT\nCOOL", size=FS_S - 0.8, fill=SHADE)
    d.wire([bmux.L(0.5), (fsm.x2, 10.3)], arrow=False)
    d.wire([(26.6, 10.3), (24.4, 10.3), (24.4, 17.2), (rtx.x2, 17.2)])
    d.t(24.1, 17.5, "byte", size=FS_S - 1.4, va="bottom", auto=[(0, -1.3), (0.2, 0.3)])
    d.cwire([(rtx.x2, 9.6), (23.8, 9.6), (23.8, 6.4), (fsm.x, 6.4)])
    d.t(24.2, 6.0, "ack", size=FS_S - 1.3, color=CTRL, va="top", auto=[(0, 1.0), (0, -0.4)])
    return d


# =====================================================================
# cmd_proc state machine
# =====================================================================
@figure("cmd_proc")
def fig_cmd_proc():
    d = Diagram(65, 54, crumb="nexys_top › accel_core › cmd_proc\nhw/rtl/core/cmd_proc.sv", hl={"cmd"})
    R = 3.0
    S = {}
    S["IDLE"] = d.state(7.0, 46.0, "IDLE", r=R, start=True)
    S["CHECK"] = d.state(24.0, 46.0, "CHECK", r=R)
    S["LOAD"] = d.state(41.0, 46.0, "LOAD", r=R)
    S["KWAIT"] = d.state(24.0, 29.0, "KWAIT", r=R)
    S["EXEC"] = d.state(41.0, 29.0, "EXEC", r=R)
    S["SEND"] = d.state(7.0, 12.0, "SEND", r=R)
    S["COPY"] = d.state(24.0, 12.0, "COPY", r=R)
    S["WR"] = d.state(41.0, 12.0, "WR", r=R)
    S["RD_HDR"] = d.state(55.5, 42.0, "RD_\nHDR", r=R)
    S["RD_ISSUE"] = d.state(55.5, 27.0, "RD_\nISSUE", r=R)
    S["RD_BYTES"] = d.state(55.5, 12.0, "RD_\nBYTES", r=R)
    f = FS_S - 0.9
    d.trans(S["IDLE"], S["CHECK"], "frame_valid", loff=(0, 1.0), size=f)
    d.trans(S["CHECK"], S["LOAD"], "length OK", loff=(0, 1.0), size=f)
    d.loop(S["LOAD"], "copy argument bytes", ang=90, size=f)
    d.trans(S["LOAD"], S["EXEC"], "all args", loff=(2.6, 0), size=f)
    d.trans(S["CHECK"], S["EXEC"], "PING,\nSTATUS", loff=(-0.4, -0.2), size=f)
    d.trans(S["CHECK"], S["COPY"], "bad length\nor opcode", rad=0.42, la=210, lb=150, loff=(0.8, 0), size=f)
    d.trans(S["EXEC"], S["KWAIT"], "RUN OK:\nk_start", loff=(0, 1.4), size=f)
    d.loop(S["KWAIT"], "wait", ang=200, size=f, loff=(-0.6, 0))
    d.trans(S["KWAIT"], S["COPY"], "k_done", loff=(-2.3, 0), size=f)
    d.trans(S["EXEC"], S["WR"], "WRITE_MEM\nin range", loff=(3.0, 2.2), size=f)
    d.loop(S["WR"], "byte → word;\nwrite every 4th", ang=0, size=f)
    d.trans(S["WR"], S["COPY"], "last word", loff=(0, 1.0), size=f)
    d.trans(S["EXEC"], S["COPY"], "reply or\nerror", loff=(1.6, 2.4), size=f)
    d.trans(S["EXEC"], S["RD_HDR"], "READ_MEM\nin range", loff=(-1.0, 1.6), size=f)
    d.trans(S["RD_HDR"], S["RD_ISSUE"], "status byte", loff=(3.6, 0), size=f)
    d.trans(S["RD_ISSUE"], S["RD_BYTES"], "word read", loff=(3.6, 2.0), rad=0.0, la=-70, lb=70, size=f)
    d.trans(S["RD_BYTES"], S["RD_ISSUE"], "next\nword", rad=0.0, la=110, lb=250, loff=(-3.4, 0), size=f)
    d.loop(S["RD_BYTES"], "4 bytes", ang=330, size=f)
    d.trans(S["RD_BYTES"], S["SEND"], "last byte", rad=-0.24, la=240, lb=300, size=f)
    d.loop(S["COPY"], "rbuf → tx_buf", ang=250, size=f, loff=(-1.0, 0))
    d.trans(S["COPY"], S["SEND"], "all bytes", loff=(0, 1.0), size=f)
    d.loop(S["SEND"], "tx_busy", ang=235, size=f)
    d.trans(S["SEND"], S["IDLE"], "!tx_busy:\ntx_start", loff=(-3.4, 0), size=f)
    d.t(
        0.5,
        53.8,
        "Every scratchpad write happens after its bounds check. tb_we is high in COPY,\n"
        "RD_HDR and RD_BYTES; port A is enabled in RD_ISSUE and one clock after every fourth WR byte.",
        size=FS_S - 0.9,
        ha="left",
        va="top",
        color=MUTED,
    )
    return d


# =====================================================================
# kernel_engine
# =====================================================================
@figure("kernel_engine")
def fig_kernel_engine():
    d = Diagram(65, 64, crumb="nexys_top › accel_core › kernel_engine\nhw/rtl/core/kernel_engine.sv", hl={"kern"})
    d.t(0.4, 63.3, "(a) Control", size=FS_S + 0.6, ha="left", weight="bold")
    R = 2.4
    S = {}
    S["IDLE"] = d.state(5.0, 50.0, "IDLE", r=R, start=True)
    S["FILL"] = d.state(18.0, 57.0, "FILL", r=R)
    S["RA"] = d.state(18.0, 47.0, "RA", r=R)
    S["RB"] = d.state(29.0, 47.0, "RB", r=R)
    S["RC"] = d.state(40.0, 47.0, "RC", r=R)
    S["ISSUE"] = d.state(51.0, 47.0, "ISSUE", r=R)
    S["DRAIN"] = d.state(51.0, 57.0, "DRAIN", r=R)
    S["EVU"] = d.state(18.0, 38.0, "EVU", r=R)
    S["FIN"] = d.state(61.0, 38.0, "FIN", r=R)
    f = FS_S - 1.1
    d.trans(S["IDLE"], S["FILL"], "FILL", size=f)
    d.trans(S["IDLE"], S["RA"], "FPU", size=f)
    d.trans(S["IDLE"], S["EVU"], "EVU", size=f)
    d.trans(S["RA"], S["RB"], size=f)
    d.trans(S["RB"], S["RC"], size=f)
    d.trans(S["RC"], S["ISSUE"], size=f)
    d.loop(S["ISSUE"], "!req_ready", ang=0, size=f)
    d.trans(S["ISSUE"], S["RA"], "accepted, more to issue", rad=-0.26, la=235, lb=305, size=f, lxy=(34.5, 43.4))
    d.trans(S["ISSUE"], S["DRAIN"], "last accepted", size=f)
    d.loop(S["FILL"], "i < count − 1", ang=90, size=f)
    d.trans(S["DRAIN"], S["FIN"], "last flag\nwritten", la=-30, lb=100, rad=-0.3, size=f)
    d.trans(S["EVU"], S["FIN"], "evu_done", size=f)
    d.t(
        23.0,
        60.6,
        "FILL ends at i = count − 1; NOP, or a count of 0, goes straight to FIN",
        size=f,
        color=MUTED,
        ha="left",
    )
    d.t(
        36.0,
        34.6,
        "FIN pulses done with cycles (every clock from start), aux (OR of all flags) and status, then IDLE",
        size=f,
        color=MUTED,
        ha="center",
    )

    # ---- (b) datapath ----
    d.t(
        0.4,
        31.4,
        "(b) Datapath of the FPU array kernel. While state = EVU, evu_core drives every mux input marked E.",
        size=FS_S + 0.6,
        ha="left",
        weight="bold",
    )
    regs = d.reg(
        0.8, 18.0, 7.6, 9.6, "i, count,\nbase, a_base,\nb_base, r_base,\nf_base, fop,\nj, flags_or", size=FS_S - 1.4
    )
    adr = d.logic(10.0, 18.6, 6.4, 8.4, "address\nadders:\nbase + i\na_base + i\nb_base + i", size=FS_S - 1.4)
    ins, out, sel = d.mux(18.6, 15.0, 2.6, 13.6, labels=("F", "A", "B", "E"))
    d.wire([regs.R(0.5), adr.L(0.5)])
    for k in range(3):
        d.wire([(adr.x2, ins[k][1]), ins[k]])
    d.wire([(17.4, 11.6), (17.4, ins[3][1]), ins[3]])
    d.t(17.0, 11.2, "evu_m_addr", size=FS_S - 1.3, family=MONO, ha="right", va="top")
    d.cwire([(sel[0], 12.6), sel])
    d.t(sel[0] + 0.5, 12.4, "state", size=FS_S - 1.2, color=CTRL, ha="left", va="top")
    mem = d.mem(
        23.4,
        13.2,
        8.6,
        15.6,
        "scratch_\nmem",
        sub="\nA: addr in,\nrdata out\n\n\nB: write\nonly",
        size=FS_S,
        subsize=FS_S - 1.2,
    )
    d.wire([out, (mem.x, out[1])])
    aq = d.reg(36.0, 23.6, 5.0, 3.0, "a_q", size=FS_S - 0.6)
    bq = d.reg(36.0, 18.6, 5.0, 3.0, "b_q", size=FS_S - 0.6)
    d.wire([(mem.x2, 22.6), (34.4, 22.6), (34.4, 25.1), aq.L(0.5)], dots=[(34.4, 22.6)])
    d.wire([(34.4, 22.6), (34.4, 20.1), bq.L(0.5)])
    d.t(33.0, 22.9, "rdata", size=FS_S - 1.5, family=MONO, va="bottom", auto=[(0, -1.2), (0.2, 0.4), (-0.2, -1.6)])
    d.t(aq.cx, aq.y2 + 0.3, "load in RB", size=FS_S - 1.4, color=CTRL, va="bottom")
    d.t(bq.cx, bq.y - 0.9, "load in RC", size=FS_S - 1.4, color=CTRL, va="top")
    ins2, out2, sel2 = d.mux(43.4, 15.6, 2.6, 12.0, labels=("A", "E"))
    d.wire([aq.R(0.5), (42.4, 25.1), (42.4, ins2[0][1] + 0.6), (43.4, ins2[0][1] + 0.6)])
    d.wire([bq.R(0.5), (42.4, 20.1), (42.4, ins2[0][1] - 0.6), (43.4, ins2[0][1] - 0.6)])
    d.wire([(42.0, 12.2), (42.9, 12.2), (42.9, ins2[1][1]), ins2[1]])
    d.t(41.6, 12.0, "evu_req", size=FS_S - 1.3, family=MONO, ha="right", va="center")
    d.cwire([(sel2[0], 13.6), sel2])
    d.t(sel2[0] + 0.5, 13.4, "in_evu", size=FS_S - 1.3, color=CTRL, family=MONO, ha="left", va="top")
    fpu = d.box(48.0, 16.4, 7.6, 10.4, "fpu", sub="op = fop\ntag =\ni[7:0]", size=FS)
    d.wire([out2, (fpu.x, out2[1])])
    wb = d.logic(
        57.6, 16.4, 7.0, 10.4, "write-back:\nresult →\nr[j];\nnext clock\nflags →\nf[j]; j + 1", size=FS_S - 1.4
    )
    d.wire([fpu.R(0.5), wb.L(0.5)])
    d.cwire([(fpu.cx, fpu.y), (fpu.cx, 13.6), (52.8, 13.6)], arrow=False)
    d.t(53.2, 13.6, "req_ready → FSM", size=FS_S - 1.3, color=CTRL, family=MONO, ha="left")
    d.wire(
        [wb.B(0.5), (61.1, 9.6), (27.7, 9.6), (27.7, mem.y)],
    )
    d.t(
        44.0, 9.2, "port B: b_we, b_addr (r_base + j, then f_base + j), b_wdata", size=FS_S - 1.4, family=MONO, va="top"
    )
    d.t(
        0.4,
        6.4,
        "An element takes four clocks (RA, RB, RC, ISSUE): port A returns one word per clock and each element\n"
        "needs two. RC is there for timing only: RAM data arrives late in the clock, so it gets a register before the\n"
        "FPU. Results return in issue order (a run uses one op) and are written while later operands are fetched.",
        size=FS_S - 0.9,
        ha="left",
        va="top",
        color=MUTED,
    )
    return d


@figure("kernel_timing")
def fig_kernel_timing():
    d = Diagram(
        65,
        32,
        crumb="kernel_engine: FPU array kernel running ADD (7 clocks from acceptance to rsp_valid)\n"
        "hw/rtl/core/kernel_engine.sv",
        hl={"kern"},
    )
    P = 3.1
    x0 = 12.6
    n = 16
    y = 27.6
    dy = 2.55
    d.clock_wave(x0, y, P, n, hgt=1.3)
    for k in range(n):
        d.t(x0 + (k + 0.5) * P, y + 2.1, str(k), size=FS_S - 1.2, color=MUTED)
        d.ax.plot([x0 + k * P] * 2, [y - 9 * dy - 0.4, y], color="#d8d8d8", lw=0.4, zorder=0, gid="grid")
    st = ["RA", "RB", "RC", "ISSUE"] * 4
    d.bus_wave(x0, y - dy, P, st, label="state", size=FS_S - 1.6)
    d.bit_wave(x0, y - 2 * dy, P, [1, 1, 0, 0] * 4, label="m_en", hgt=1.3)
    ma = [None if s not in ("RA", "RB") else ("a" if s == "RA" else "b") + str(k // 4) for k, s in enumerate(st)]
    d.bus_wave(x0, y - 3 * dy, P, ma, label="m_addr", size=FS_S - 1.4)
    md = [None] * n
    for e in range(4):
        md[e * 4 + 1] = f"a{e}"
        md[e * 4 + 2] = f"b{e}"
    d.bus_wave(x0, y - 4 * dy, P, md, label="m_rdata", size=FS_S - 1.4)
    aq = [f"a{(k - 2) // 4}" if k >= 2 else None for k in range(n)]
    bq = [f"b{(k - 3) // 4}" if k >= 3 else None for k in range(n)]
    d.bus_wave(x0, y - 5 * dy, P, aq, label="a_q", size=FS_S - 1.4)
    d.bus_wave(x0, y - 6 * dy, P, bq, label="b_q", size=FS_S - 1.4)
    d.bit_wave(x0, y - 7 * dy, P, [1 if s == "ISSUE" else 0 for s in st], label="req_valid", hgt=1.3)
    rsp = [0] * n
    bw = [None] * n
    for e in range(3):
        k = 3 + 4 * e + 7
        if k < n:
            rsp[k] = 1
            bw[k] = f"r[{e}]"
        if k + 1 < n:
            bw[k + 1] = f"f[{e}]"
    d.bit_wave(x0, y - 8 * dy, P, rsp, label="rsp_valid", hgt=1.3)
    d.bus_wave(x0, y - 9 * dy, P, bw, label="port B", size=FS_S - 1.6)
    # accepted at the end of clock 3, result valid in clock 10
    ya = y - 8 * dy + 0.75
    d.cwire([(x0 + 4 * P, ya), (x0 + 10 * P, ya)], lw=0.6)
    d.cwire([(x0 + 4 * P, ya - 0.35), (x0 + 4 * P, ya + 0.35)], arrow=False, lw=0.6)
    d.t(x0 + 7 * P, ya + 0.2, "7 clocks", size=FS_S - 1.2, color=CTRL, va="bottom")
    return d


# =====================================================================
# fpu: dispatch, five units, result merge
# =====================================================================
@figure("fpu")
def fig_fpu():
    d = Diagram(90, 52, crumb="nexys_top › accel_core › kernel_engine › fpu\nhw/rtl/fp/fpu.sv", hl={"fpu"})
    io(d, 0.4, 47.0, "req_valid\nreq_op (5)\nreq_a (32)\nreq_b (32)\nreq_tag (8)", ha="left", va="top", size=FS_S - 0.6)
    dec = d.box(
        9.6,
        30.0,
        9.6,
        18.6,
        "dispatch",
        sub="decode req_op:\n\nADD, SUB → add\nMUL → mul\nDIV, SQRT → ds\nSIN … LN → cord\neverything else\n→ misc",
        subsize=FS_S - 1.0,
    )
    d.wire([(0.4, 39.0), (dec.x, 39.0)])
    rdy = d.box(
        9.6,
        4.0,
        9.6,
        21.6,
        "req_ready",
        sub=(
            "high when all hold:\n\nno urgent divide\nor root result\n\nCORDIC FIFO not\nfull, its oldest\nunder "
            "32 clocks\n\nDIV, SQRT: a\nqueue place free\n\nCORDIC: a FIFO\nslot unreserved"
        ),
        subsize=FS_S - 1.1,
    )
    d.wire([(rdy.x, 14.8), (0.4, 14.8)])
    io(d, 0.4, 14.3, "req_ready", ha="left", va="top", size=FS_S - 0.6)
    d.cwire([(rdy.cx, rdy.y2), (rdy.cx, dec.y)])
    d.t(rdy.cx + 0.5, 27.8, "fire = valid · ready", size=FS_S - 1.2, color=CTRL, ha="left")
    ux, uw = 30.0, 19.0
    units = {
        "add": d.box(ux, 43.6, uw, 5.6, "fp_addsub", sub="6 stages, one per clock"),
        "mul": d.box(ux, 37.0, uw, 5.6, "fp_mul", sub="6 stages, two DSP48s"),
        "misc": d.box(ux, 30.4, uw, 5.6, "fp_misc", sub="6 stages: I2F … LE, MOVE"),
        "ds": d.box(
            ux,
            18.6,
            uw,
            9.4,
            "fp_divsqrt",
            sub=(
                "shared divide / root pipeline,\n26 clocks; 32-entry queue, a\nplace reserved at acceptance;\n"
                "out_urgent after 8 clocks"
            ),
        ),
        "cord": d.box(
            ux,
            4.0,
            uw,
            10.4,
            "fp_cordic",
            sub="sin, cos, atan2, hypot,\nexp, ln: 52 stages,\none per clock, cannot\nstall",
        ),
    }
    # operand bus (black) and one fire line per unit (blue)
    bx = 26.0
    lo = {k: b.cy - 1.3 for k, b in units.items()}
    hi = {k: b.cy + 1.3 for k, b in units.items()}
    d.wire([(dec.x2, 42.0), (bx, 42.0)], arrow=False, dots=[(bx, 42.0)])
    d.wire([(bx, lo["add"]), (bx, lo["cord"])], arrow=False)
    d.t(22.6, 42.3, "a, b, op, tag", size=FS_S - 1.3, va="bottom")
    for k, b in units.items():
        d.wire([(bx, lo[k]), (b.x, lo[k])], dots=[(bx, lo[k])] if k not in ("add", "cord") else [])
    for k in ("add", "mul", "misc"):
        d.cwire([(dec.x2, hi[k]), (units[k].x, hi[k])], hops=[(bx, hi[k])])
    d.cwire(
        [(dec.x2, 31.2), (21.4, 31.2), (21.4, hi["cord"]), (units["cord"].x, hi["cord"])],
        hops=[(bx, hi["cord"])],
        dots=[(21.4, hi["ds"])],
    )
    d.cwire([(21.4, hi["ds"]), (units["ds"].x, hi["ds"])], hops=[(bx, hi["ds"])])
    d.t(21.0, 22.0, "fire · is_unit", size=FS_S - 1.4, color=CTRL, ha="center", rot=90)
    # CORDIC result FIFO
    ff = d.mem(
        52.4,
        4.0,
        10.6,
        13.0,
        "CORDIC FIFO",
        sub="64 entries, LUT\nRAM: result, flags,\ntag, arrival time\n\nc_cnt: reserved\nf_cnt: stored",
        size=FS_S + 0.2,
        subsize=FS_S - 1.3,
    )
    d.wire([(units["cord"].x2, 9.2), (ff.x, 9.2)])
    # result merge: a priority multiplexer
    ins, out, sel = d.mux(68.0, 8.0, 3.2, 40.0, labels=("1", "2", "3", "4", "5"))
    d.wire([(units["add"].x2, units["add"].cy), (66.6, units["add"].cy), (66.6, ins[0][1]), ins[0]])
    d.wire([(units["mul"].x2, units["mul"].cy), (65.6, units["mul"].cy), (65.6, ins[1][1]), ins[1]])
    d.wire([(units["misc"].x2, units["misc"].cy), (64.6, units["misc"].cy), (64.6, ins[2][1]), ins[2]])
    d.wire([(units["ds"].x2, units["ds"].cy), (63.6, units["ds"].cy), (63.6, ins[3][1]), ins[3]])
    d.wire([(ff.x2, 10.5), (65.4, 10.5), (65.4, ins[4][1]), ins[4]])
    d.t(
        69.4,
        49.6,
        "priority: 1–3 (6-clock units, never two at once),\nthen 4 (divide/root queue), then 5 (FIFO)",
        size=FS_S - 1.2,
        va="bottom",
        ha="center",
    )
    orr = d.reg(74.6, 24.0, 6.4, 8.0, "rsp\nregister", size=FS_S - 0.6)
    d.wire([out, (orr.x, out[1])])
    d.wire([orr.R(0.5), (89.6, 28.0)])
    io(
        d,
        89.6,
        28.6,
        "rsp_valid\nrsp_result (32)\nrsp_flags (5)\nrsp_tag (8)",
        ha="right",
        va="bottom",
        size=FS_S - 0.6,
    )
    d.t(
        80.6,
        18.0,
        "a held result leaves\nits queue or FIFO only\nin a clock where it\nwins the port (ack)",
        size=FS_S - 1.2,
        color=MUTED,
        ha="center",
        va="top",
    )
    d.t(
        53.0,
        1.2,
        "Pipelined results appear 7 clocks after acceptance and CORDIC results 54 when the port is free. With mixed\n"
        "traffic the age rule bounds a CORDIC result's wait: 54 + 32 + 10 + 32 = 128 clocks at most.",
        size=FS_S - 1.1,
        color=MUTED,
        ha="center",
        va="center",
    )
    return d


# =====================================================================
# fp_divsqrt: the shared reciprocal / reciprocal-root pipeline (S3)
# =====================================================================
@figure("fp_divsqrt")
def fig_divsqrt():
    d = Diagram(
        90,
        50,
        crumb="nexys_top › accel_core › kernel_engine › fpu › fp_divsqrt (fp_divsqrt_core + queue)\n"
        "hw/rtl/fp/fp_divsqrt.sv",
        hl={"fpu"},
    )
    stages1 = [
        ("C", "classify,\nspecials", "A, B", "A only", False),
        ("P", "normalize", "X, D\n(1.f at bit 23)", "na, parity p", False),
        ("s1", "seed ROM", "1/d: 512 × 14", "1/√a: 1024 × 16", False),
        ("s2–s3  M1", "multiply", "D · Y0", "na · Y0 = S0", True),
        ("s4–s5  M2", "multiply", "(idle)", "S0 · Y0", True),
        ("s6", "error", "e = 1 − d·y0", "e = 1 − a·y0²", False),
        ("s7–s8  M3", "multiply", "Eh · Eh", "Eh · Eh", True),
        ("s9", "correction", "e + e²", "e/2 + 3e²/8", False),
        ("s10–s11  M4", "multiply", "Y0 · S", "(S0 >> 16) · C", True),
    ]
    stages2 = [
        ("s12", "estimate", "Y1t", "R0", False),
        ("s13–s14  M5", "multiply", "X · Y1t", "R0 · R0", True),
        ("s15", "", "Q0", "rem = N − R0²", False),
        ("s16–s17  M6", "multiply", "Q0 · D", "(idle)", True),
        ("s18", "remainder", "X·2²⁶ − Q0·D", "rem waits", False),
        ("s19", "exact fix\n−1, 0, +1", "vs D", "vs 2R0 + 1", False),
        ("K", "pack", "", "", False),
        ("R1", "round_pre", "", "", False),
        ("R2", "round_post", "", "", False),
    ]
    W, H, G = 8.0, 9.8, 1.85

    def row(stages, y, x0):
        boxes = []
        x = x0
        for name, what, div, root, mult in stages:
            b = d.box(x, y, W, H, None, fill=SHADE if mult else WHITE)
            d.t(x + W / 2, y + H - 1.0, name, size=FS_S - 0.3, weight="bold")
            if what:
                d.t(x + W / 2, y + H - 2.3, what, size=FS_S - 1.2, color=MUTED, va="top")
            if div or root:
                d.ax.plot(
                    [x + 0.4, x + W - 0.4], [y + H * 0.47, y + H * 0.47], color="#b0b0b0", lw=0.4, zorder=3, gid="grid"
                )
                d.t(x + W / 2, y + H * 0.47 + 0.35, div, size=FS_S - 1.2, va="bottom")
                d.t(x + W / 2, y + H * 0.47 - 0.35, root, size=FS_S - 1.2, va="top", color=CTRL)
            boxes.append(b)
            x += W + G
        for a, b in pairwise(boxes):
            d.wire([(a.x2, y + 1.3), (b.x, y + 1.3)])
            vreg(d, (a.x2 + b.x) / 2, y + 0.5, y + H - 0.5, None, w=0.6)
        return boxes

    io(d, 0.4, 48.6, "in_a, in_b, in_sqrt, in_tag", ha="left", va="center")
    r1 = row(stages1, 36.0, 1.0)
    r2 = row(stages2, 19.6, 1.0)
    d.wire([(1.0, 48.0), (r1[0].cx, 48.0), (r1[0].cx, r1[0].y2)], arrow=True)
    d.wire([r1[-1].B(0.5), (r1[-1].cx, 32.8), (r2[0].cx, 32.8), r2[0].T(0.5)])
    # the queue
    q = d.mem(
        77.4,
        1.2,
        11.6,
        10.0,
        "result queue",
        sub="32 entries, a place\nreserved at acceptance;\nout_urgent once the\noldest waits 8 clocks",
        size=FS_S - 0.2,
        subsize=FS_S - 1.4,
    )
    d.wire([r2[-1].B(0.5), (r2[-1].cx, q.y2)])
    d.t(89.6, 0.0, "→ FPU result merge", size=FS_S - 1.2, ha="right", va="center")
    # side band
    d.reg(
        1.0,
        13.6,
        74.0,
        2.6,
        "side band, one register per stage: sq (root or divide), sign, special result and flags, "
        "exponent, tag  (ARITH = 18 clocks of delay)",
        size=FS_S - 1.0,
    )
    d.t(
        1.0,
        7.0,
        "Shaded: the six multiply positions (two clocks each). Black text is the divide, blue the square root. "
        "M1, M3, M4\n"
        "and M5 serve both; M2 and M6 one each. 26 clocks at the FPU output for either operation, one acceptance "
        "per clock\n"
        "while the queue has an unreserved place (cnt counts reserved places, q_cnt stored results).",
        size=FS_S - 1.1,
        ha="left",
        va="center",
        color=MUTED,
    )
    d.t(88.6, 49.4, "upper line ÷  A / B", size=FS_S - 0.6, ha="right")
    d.t(88.6, 47.6, "lower line √  sqrt(A)", size=FS_S - 0.6, ha="right", color=CTRL)
    return d


# =====================================================================
# fp_cordic: the whole pipeline
# =====================================================================
@figure("fp_cordic")
def fig_cordic():
    d = Diagram(
        90,
        50,
        crumb="nexys_top › accel_core › kernel_engine › fpu › fp_cordic\n"
        "hw/rtl/fp/fp_cordic.sv, cordic_pkg.sv (generated by tools/gen_cordic.py)",
        hl={"fpu"},
    )
    io(d, 0.4, 47.6, "in_op, in_a, in_b, in_tag", ha="left", va="center")
    st1 = d.box(1.0, 9.0, 9.0, 36.0, None)
    d.t(5.5, 43.6, "stage 1", size=FS_S, weight="bold")
    d.t(
        5.5,
        41.8,
        "unpack a, b\n\nspecial values\n(NaN, 0, ∞) and\ntiny inputs:\nanswer decided\nnow, carried\nto the end\n"
        "(done bit)\n\nread the\nPayne–Hanek\nwindow ROM:\n96 bits of 2/π\nby exponent,\nor 1/ln2 for exp",
        size=FS_S - 1.2,
        va="top",
    )
    d.wire([(1.0, 47.0), (5.5, 47.0), (5.5, 45.0)])
    rows = [
        (
            "sin, cos, exp",
            [
                "24 × 96 multiply:\nfour 24 × 24 DSP\nproducts (2–3)",
                "add partial\nproducts\nin pairs (4)",
                "final add:\nquadrant + fraction\nf, or t = |x|/ln2 (5)",
            ],
        ),
        (
            "atan2, hypot",
            [
                "normalize both\nsignificands, sort\nB ≥ S, gap d (2–3)",
                "× K/2 on a DSP\n(gain correction,\nhalved) (4–5)",
                "",
            ],
        ),
        ("ln", ["fold m at √2;\nnear 1: d = x − 1\nis exact (2–3)", "|e| · ln2/2\non a DSP\n(4–5)", ""]),
    ]
    y0s = [33.6, 21.6, 9.6]
    for (label, cells), y in zip(rows, y0s, strict=True):
        d.t(12.0, y + 11.0, label, size=FS_S - 0.6, ha="left", weight="bold", color=CTRL)
        x = 12.0
        for k, c in enumerate(cells):
            if not c:
                x += 10.6
                continue
            d.logic(x, y, 9.6, 8.4, c, size=FS_S - 1.4)
            if k > 0:
                d.wire([(x - 1.0, y + 4.2), (x, y + 4.2)])
            x += 10.6
    for k in range(3):
        d.wire([(st1.x2, y0s[k] + 4.2), (12.0, y0s[k] + 4.2)])
    ld = d.box(44.0, 9.0, 9.4, 36.0, None)
    d.t(48.7, 43.6, "stage 6", size=FS_S, weight="bold")
    d.t(
        48.7,
        41.8,
        "load x0, y0, z0\nand the mode:\n\nsin/cos: fold f\npast 1/2, swap\nsin and cos\n(ROT, z in\nquarter "
        "turns)\n\natan2/hypot:\nS >> d (VEC;\nLIN for tiny\natan2)\n\nexp: HROT\nln: HVEC, or\nLIN near 1",
        size=FS_S - 1.2,
        va="top",
    )
    for k, y in enumerate(y0s):
        xe = 12.0 + (3 if k == 0 else 2) * 10.6 - 1.0
        d.wire([(xe, y + 4.2), (ld.x, y + 4.2)])
    # CORDIC iterations
    d.region(55.4, 9.0, 16.2, 36.0, None, ls="-", lw=0.8)
    d.t(63.5, 43.6, "42 iteration stages", size=FS_S, weight="bold")
    for k in range(6):
        y = 37.6 - k * 4.6
        lab = ["stage 0", "stage 1", "stage 2", "⋮", "stage 40", "stage 41"][k]
        if lab == "⋮":
            d.t(63.5, y + 1.6, "⋮", size=FS)
            continue
        d.box(57.4, y, 12.2, 3.0, lab, size=FS_S - 1.0, weight="normal")
        if k < 5:
            d.wire([(63.5, y), (63.5, y - 1.6)], arrow=True)
    d.t(63.5, 10.8, "x, y, z + side band;\nshift-and-add only", size=FS_S - 1.4, color=MUTED)
    d.wire([(ld.x2, 39.1), (57.4, 39.1)])
    # small-angle path
    sm = d.logic(
        44.0,
        1.0,
        27.6,
        6.2,
        "small-angle path for sin t = t when f′ < 2⁻¹³: LZC, × π/2 on DSPs,\n"
        "then a delay line in shift-register LUTs so it lands with the CORDIC output",
        size=FS_S - 1.3,
    )
    d.wire([(48.7, ld.y), (48.7, sm.y2)])
    # back end
    be = d.box(73.4, 9.0, 15.4, 36.0, None)
    d.t(81.1, 43.6, "stages 49–52", size=FS_S, weight="bold")
    d.t(
        81.1,
        41.6,
        "49: pick x, y, z or\nthe small-angle\nvalue; LZC; exponent\n\n50: normalize to\n26 bits (G, sticky)\n\n"
        "51: round_pre\n\n52: round_post;\nspecial answer if\ndone; output\nregister",
        size=FS_S - 1.2,
        va="top",
    )
    d.wire([(69.6, 14.6), (be.x, 14.6)])
    d.wire([(sm.x2, 4.1), (81.1, 4.1), (81.1, be.y)])
    d.t(89.6, 47.6, "out_result, out_flags, out_tag", size=FS_S - 0.6, ha="right", family=MONO)
    d.wire([be.T(0.5), (81.1, 46.8)], arrow=True)
    # valid shift register
    d.t(
        1.0,
        6.2,
        "valid: one shift register of 51 bits\n(the only state that resets)",
        size=FS_S - 1.2,
        ha="left",
        va="top",
        color=MUTED,
    )
    return d


@figure("cordic_stage")
def fig_cordic_stage():
    d = Diagram(
        65, 44, crumb="fp_cordic › g_stage[i]: one of 42 identical iteration stages\nhw/rtl/fp/fp_cordic.sv", hl={"fpu"}
    )
    # input registers
    rx = d.reg(2.0, 34.0, 8.0, 3.4, "x[i]", size=FS_S)
    ry = d.reg(2.0, 22.0, 8.0, 3.4, "y[i]", size=FS_S)
    rz = d.reg(2.0, 10.0, 8.0, 3.4, "z[i]", size=FS_S)
    rs = d.reg(2.0, 2.0, 8.0, 3.4, "side[i]", size=FS_S)
    # shifters
    shx = d.logic(15.0, 28.0, 9.0, 3.4, "x >>> s", size=FS_S)
    shy = d.logic(15.0, 18.6, 9.0, 3.4, "y >>> s\n(0 if LIN)", size=FS_S - 0.8)
    # adders
    ax_ = d.op(38.0, 35.7, "±", r=1.6)
    ay_ = d.op(38.0, 23.7, "±", r=1.6)
    az_ = d.op(38.0, 11.7, "±", r=1.6)
    rom = d.logic(
        15.0,
        4.6,
        13.0,
        5.2,
        "step angle c by mode\nROT atan(2⁻ⁱ) · 2/π\nVEC atan(2⁻ⁱ)\nHROT, HVEC atanh\nLIN 2⁻ⁱ",
        size=FS_S - 1.3,
    )
    # wires: x path
    d.wire([rx.R(0.5), (36.4, 35.7)], dots=[(12.0, 35.7)])
    d.wire([(12.0, 35.7), (12.0, 29.7), shx.L(0.5)])
    d.wire([ry.R(0.5), (36.4, 23.7)], dots=[(12.6, 23.7)])
    d.wire([(12.6, 23.7), (12.6, 20.3), shy.L(0.5)])
    d.wire([rz.R(0.5), (36.4, 11.7)])
    # cross terms: y step into x, x step into y
    d.wire([shy.R(0.5), (34.6, 20.3), (34.6, 32.4), (38.0, 32.4), (38.0, 34.1)])
    d.wire([shx.R(0.5), (30.0, 29.7), (30.0, 26.6), (38.0, 26.6), (38.0, 25.3)])
    d.t(35.0, 33.0, "y step", size=FS_S - 1.4, ha="right", va="bottom")
    d.t(30.4, 27.1, "x step", size=FS_S - 1.4, ha="left", va="bottom")
    d.wire([(rom.x2, 7.2), (38.0, 7.2), (38.0, 10.1)])
    d.t(36.8, 7.6, "c", size=FS_S - 1.0, va="bottom", ha="center")
    # direction logic
    dl = d.logic(
        44.0,
        1.2,
        19.6,
        6.4,
        "ccw = ROT, HROT: z ≥ 0;  VEC, HVEC, LIN: y < 0\n"
        "x subtracts when ccw ⊕ hyperbolic;  y adds when ccw\n"
        "z subtracts when ccw ⊕ zneg",
        size=FS_S - 1.4,
    )
    d.cwire([rs.R(0.5), (dl.x, 3.7)], hops=[])
    d.cwire([(dl.x + 2.0, dl.y2), (dl.x + 2.0, 15.4), (43.4, 15.4), (43.4, 39.4), (38.0, 39.4), (38.0, 37.3)])
    d.cwire([(43.4, 20.0), (38.0, 20.0), (38.0, 22.1)], dots=[(43.4, 20.0)])
    d.cwire([(43.4, 15.4), (38.0, 15.4), (38.0, 13.3)], dots=[(43.4, 15.4)])
    d.t(43.8, 30.0, "add or\nsubtract", size=FS_S - 1.3, color=CTRL, ha="left")
    d.cwire([(12.0 + 0.0, 3.7), (12.0, 3.7)], arrow=False)
    d.t(20.0, 3.2, "mode, zneg", size=FS_S - 1.3, color=CTRL, va="top", auto=[(12.0, 0)])
    # shift amount
    d.t(
        19.5,
        33.6,
        "s = i, or hshift(i) in hyperbolic modes:\n1, 2, 3, 4, 4, 5, …, 13, 13, 14, …",
        size=FS_S - 1.4,
        color=MUTED,
        va="bottom",
    )
    # output registers
    ox = d.reg(50.0, 34.0, 9.0, 3.4, "x[i+1]", size=FS_S)
    oy = d.reg(50.0, 22.0, 9.0, 3.4, "y[i+1]", size=FS_S)
    oz = d.reg(50.0, 10.0, 9.0, 3.4, "z[i+1]", size=FS_S)
    d.wire([(ax_.x2, 35.7), ox.L(0.5)], hops=[(43.4, 35.7)])
    d.wire([(ay_.x2, 23.7), oy.L(0.5)], hops=[(43.4, 23.7)])
    d.wire([(az_.x2, 11.7), oz.L(0.5)], hops=[(46.0, 11.7)])
    d.t(54.5, 40.0, "x, y: 46 bits (44 fraction)\nz: 51 bits", size=FS_S - 1.3, color=MUTED, va="bottom")
    return d


# =====================================================================
# evu_core
# =====================================================================
@figure("evu_core")
def fig_evu():
    d = Diagram(90, 60, crumb="nexys_top › accel_core › kernel_engine › evu_core\nhw/rtl/evu/evu_core.sv", hl={"evu"})
    # ---- load phase ----
    ld = d.region(0.6, 50.0, 64.0, 9.4, "load phase: DESC, CHECK, PROG, KONST", ls="-", lw=0.7, size=FS_S + 0.2)
    c1 = d.logic(
        1.6,
        50.8,
        12.4,
        5.6,
        "copy reads through\nport A: address →\nRAM → rd_q\n(3 clocks, 1 word\nper clock)",
        size=FS_S - 1.4,
    )
    c2 = d.reg(
        16.0,
        50.8,
        14.4,
        5.6,
        "descriptor registers:\nmode, prog, length,\nconst, count, n0–n2 − 1,\nr, f, table base + dim",
        size=FS_S - 1.4,
    )
    c3 = d.logic(
        32.4,
        50.8,
        15.4,
        5.6,
        "CHECK: n0·n1·n2 by shift\nand add (2 × 16 clocks);\nevery span inside the\nscratchpad; else refuse",
        size=FS_S - 1.4,
    )
    c4 = d.logic(
        49.8,
        50.8,
        13.8,
        5.6,
        "PROG: words → program\nmemory, each checked\nKONST: constants →\nregister bank 31",
        size=FS_S - 1.4,
    )
    for a, b in ((c1, c2), (c2, c3), (c3, c4)):
        d.wire([a.R(0.5), b.L(0.5)])
    # ---- the instruction pipeline ----
    py, ph = 31.0, 10.0
    names = [
        ("S0", "pick a\ncontext:\nready ⇄ retry\nturns; new\nonly if both\nempty"),
        ("S1", "read\nprogram\nmemory\nat pc"),
        ("S2", "instruction\nword out\nof the\nblock RAM"),
        ("S3", "decode op,\nlast, dst,\na, b; LOAD:\ntable, dim,\nindex"),
        ("S4", "register\nreads\n{bank, reg};\nLOAD: base\n+ index"),
        ("S5", "RAM data\narrives:\ncapture\noperands"),
        ("S6", "offer to\nthe FPU;\ntag =\ncontext"),
    ]
    xs = [1.0, 10.6, 19.2, 27.8, 37.4, 47.0, 56.0]
    ws = [8.0, 7.0, 7.0, 8.0, 8.0, 7.4, 7.4]
    stg = []
    for (n, txt), x, w in zip(names, xs, ws, strict=True):
        b = d.box(x, py, w, ph, None)
        d.t(x + w / 2, py + ph - 0.9, n, size=FS_S, weight="bold")
        d.t(x + w / 2, py + ph - 1.9, txt, size=FS_S - 1.6, va="top")
        stg.append(b)
    for a, b in pairwise(stg):
        d.wire([(a.x2, py + 1.2), (b.x, py + 1.2)])
    # memories above the pipeline
    pm = d.mem(10.6, 42.6, 15.6, 5.6, "program memory", sub="256 × 32 block RAM", size=FS_S - 0.2, subsize=FS_S - 1.2)
    d.wire([(14.1, py + ph), (14.1, pm.y)])
    d.wire([(22.7, pm.y), (22.7, py + ph)])
    tb = d.mem(
        27.8, 42.6, 8.0, 5.6, "tables", sub="idx_mem[32],\npt_mem[32]\n(LUT RAM)", size=FS_S - 0.2, subsize=FS_S - 1.5
    )
    d.wire([(31.8, tb.y), (31.8, py + ph)])
    sp = d.box(
        39.0,
        42.6,
        14.6,
        5.6,
        "scratch_mem port A",
        sub="copy reads, then LOAD reads",
        ls=(0, (3, 2)),
        size=FS_S - 0.2,
        subsize=FS_S - 1.3,
    )
    d.wire([(41.4, py + ph), (41.4, sp.y)])
    d.wire([(50.8, sp.y), (50.8, py + ph)])
    d.wire([(46.3, sp.y2), (46.3, ld.y)], start=True)
    # FPU
    fpu = d.box(
        66.6, 29.0, 8.2, 14.0, "fpu", sub="shared with\nthe array\nkernel;\ntag = context", ls=(0, (3, 2)), size=FS
    )
    d.wire([stg[-1].R(0.6), (fpu.x, py + ph * 0.6)])
    # write-back
    wb = d.box(
        77.0,
        29.0,
        12.6,
        14.0,
        "W0, W1",
        sub=(
            "tag → context:\ndst, last, next pc\nfrom the in-flight\ntables; OR its\nflags; write the\nregister; "
            "push the\ncontext to ready"
        ),
        subsize=FS_S - 1.4,
    )
    d.wire([fpu.R(0.5), wb.L(0.5)])
    # register file below the pipeline
    rf = d.mem(
        37.4,
        19.0,
        17.0,
        8.0,
        "register file",
        sub="two block-RAM copies (2 reads, 1 write)\n2048 × 32 = 32 banks × 64\ncontexts 0–30; bank 31: constants",
        size=FS_S,
        subsize=FS_S - 1.4,
    )
    d.wire([(40.0, py), (40.0, rf.y2)])
    d.wire([(51.2, rf.y2), (51.2, py)])
    d.wire([(79.0, wb.y), (79.0, 25.0), (rf.x2, 25.0)], hops=[(59.7, 25.0)])
    d.t(66.0, 25.4, "result → R[ctx][dst]", size=FS_S - 1.3, va="bottom")
    # queues and the grid walker
    rq = d.mem(1.0, 18.0, 8.0, 6.4, "ready\nFIFO", sub="32 × {ctx,\npc, fin}", size=FS_S - 0.4, subsize=FS_S - 1.5)
    tq = d.mem(1.0, 8.0, 8.0, 6.4, "retry\nFIFO", sub="32 × {ctx,\npc}", size=FS_S - 0.4, subsize=FS_S - 1.5)
    od = d.reg(
        11.4,
        8.0,
        13.6,
        16.4,
        "grid odometer\ni0, i1, i2 (last\ndimension fastest)\nand point number\n\nfresh: contexts\nhanded out so "
        "far\n\npending ≤ 32",
        size=FS_S - 1.3,
    )
    d.wire([(5.0, rq.y2), (5.0, py)])
    d.wire([(tq.x2, 11.2), (9.8, 11.2), (9.8, 26.0), (8.2, 26.0), (8.2, py)])
    d.wire([(od.cx, od.y2), (od.cx, 28.0), (6.6, 28.0), (6.6, py)], hops=[(8.2, 28.0)])
    # refused offers go to the retry queue
    d.wire([(59.7, py), (59.7, 4.6), (5.0, 4.6), (5.0, tq.y)], hops=[])
    d.t(
        31.0, 4.2, "refused by the FPU (req_ready low): context → retry FIFO, nothing stalls", size=FS_S - 1.2, va="top"
    )
    d.wire([(88.8, wb.y), (88.8, 2.2), (0.4, 2.2), (0.4, 21.2), (rq.x, 21.2)])
    d.t(
        60.0,
        1.8,
        "every result: context → ready FIFO (pc + 1, or pc 0 and fin after the last instruction)",
        size=FS_S - 1.2,
        va="top",
    )
    # finished points
    acc = d.box(
        66.6,
        14.0,
        10.8,
        8.0,
        "fp_accum",
        sub="reduce: one\nexact sum;\nr, f at the end",
        size=FS_S + 0.2,
        subsize=FS_S - 1.3,
    )
    of = d.mem(
        78.4,
        14.0,
        9.2,
        8.0,
        "output FIFO",
        sub="map: 32 ×\n{point, result,\nflags} → r[i], f[i]",
        size=FS_S - 0.2,
        subsize=FS_S - 1.4,
    )
    d.wire([(83.0, wb.y), (83.0, of.y2)])
    d.wire([(81.0, wb.y), (81.0, 23.4), (72.0, 23.4), (72.0, acc.y2)], hops=[])
    d.t(76.6, 22.9, "last instruction", size=FS_S - 1.4, va="top", color=MUTED)
    d.wire([of.B(0.5), (of.cx, 9.2)])
    d.wire([acc.B(0.5), (72.0, 9.2)])
    d.t(78.0, 8.8, "port B writes", size=FS_S - 1.2, va="top")
    return d


@figure("evu_control")
def fig_evu_control():
    d = Diagram(
        65,
        56,
        crumb="evu_core: run phases, instruction word, descriptor\nhw/rtl/evu/evu_core.sv, spec/accel.toml [evu]",
        hl={"evu"},
    )
    d.t(0.4, 55.3, "(a) Run phases", size=FS_S + 0.6, ha="left", weight="bold")
    R = 2.6
    S = {}
    S["IDLE"] = d.state(4.0, 46.0, "IDLE", r=R, start=True)
    S["DESC"] = d.state(13.0, 46.0, "DESC", r=R)
    S["CHECK"] = d.state(22.0, 46.0, "CHECK", r=R)
    S["PROG"] = d.state(31.0, 46.0, "PROG", r=R)
    S["KONST"] = d.state(40.0, 46.0, "KONST", r=R)
    S["RUN"] = d.state(49.0, 46.0, "RUN", r=R)
    S["SUM"] = d.state(58.5, 38.0, "SUM", r=R)
    S["WRITE_F"] = d.state(49.0, 30.0, "WRITE\n_F", r=R)
    S["FIN"] = d.state(22.0, 30.0, "FIN", r=R)
    f = FS_S - 1.1
    d.trans(S["IDLE"], S["DESC"], size=f)
    d.trans(S["DESC"], S["CHECK"], size=f)
    d.trans(S["CHECK"], S["PROG"], size=f)
    d.trans(S["PROG"], S["KONST"], size=f)
    d.trans(S["KONST"], S["RUN"], size=f)
    d.trans(S["RUN"], S["SUM"], "reduce:\nall done", size=f)
    d.trans(S["SUM"], S["WRITE_F"], "acc_valid:\nwrite r", size=f)
    d.trans(S["WRITE_F"], S["FIN"], "write f", size=f)
    d.trans(S["RUN"], S["FIN"], "map: all points written", size=f, la=225, lb=35, rad=0.0)
    d.trans(S["CHECK"], S["FIN"], "bad arg\nor address", size=f)
    d.trans(S["PROG"], S["FIN"], "bad\ninstruction", size=f)
    d.trans(S["FIN"], S["IDLE"], "done", size=f, la=180, lb=270, rad=-0.4)
    d.t(
        36.0,
        24.6,
        "A refused run writes nothing; its status (BAD_ARG, BAD_ADDR) becomes cmd_proc's reply.",
        size=FS_S - 1.1,
        color=MUTED,
    )

    d.t(
        0.4,
        21.4,
        "(b) Instruction word: R[dst] = op(a, b); a source with bit 6 set names constant [5:0]",
        size=FS_S + 0.6,
        ha="left",
        weight="bold",
    )
    d.fields(
        2.0,
        14.6,
        0,
        3.0,
        [
            ("op", 9.0, "31:27", SHADE),
            ("last", 3.6, "26", None),
            ("dst", 10.2, "25:20", None),
            ("a  (LOAD: table)", 13.0, "19:13", None),
            ("b", 13.0, "12:6", None),
            ("—", 10.2, "5:0", MEM),
        ],
    )
    d.t(
        2.0,
        13.8,
        "op: an FPU op 0–17, or 31 = LOAD (R[dst] = table a at this point's index along the table's dimension)",
        size=FS_S - 1.2,
        ha="left",
        va="top",
        color=MUTED,
    )

    d.t(0.4, 10.2, "(c) Descriptor: 16 words at the address RUN gives", size=FS_S + 0.6, ha="left", weight="bold")
    d.fields(
        0.6,
        2.4,
        0,
        3.6,
        [
            ("mode", 3.8, "0", SHADE),
            ("prog", 3.8, "1", None),
            ("len", 3.6, "2", None),
            ("const", 4.2, "3", None),
            ("count", 4.2, "4", None),
            ("n0", 3.4, "5", None),
            ("n1", 3.4, "6", None),
            ("n2", 3.4, "7", None),
            ("r", 3.0, "8", None),
            ("f", 3.0, "9", None),
            ("6 tables: base | dim << 16", 27.0, "10–15", MEM),
        ],
        size=FS_S - 1.0,
    )
    d.t(
        0.6,
        1.6,
        "mode bit 0: reduce (one exact sum) or map (one result per point); unused grid dimensions hold 1",
        size=FS_S - 1.2,
        ha="left",
        va="top",
        color=MUTED,
    )
    return d


# =====================================================================
# fp_accum
# =====================================================================
@figure("fp_accum")
def fig_accum():
    d = Diagram(65, 50, crumb="evu_core › fp_accum: exact sum of fp32 terms\nhw/rtl/fp/fp_accum.sv", hl={"evu"})
    io(d, 0.4, 48.6, "in_valid, in_value (fp32 term)", ha="left", va="center")
    s1 = d.logic(
        1.0,
        40.2,
        30.0,
        5.8,
        "stage 1: m = ±(1.f as a 24-bit integer), signed 25 bits\nshift = max(e, 1) − 1;  ∞, NaN only set seen_* bits",
        size=FS_S - 1.0,
    )
    d.wire([(3.0, 48.0), (3.0, s1.y2)])
    s2 = d.logic(
        34.0,
        40.2,
        30.0,
        5.8,
        "stage 2: word = m << shift[4:0] (64 bits)\n"
        "segment lo = shift[7:5], hi = lo + 1;\nabove hi: all ones if the term is negative",
        size=FS_S - 1.0,
    )
    d.wire([s1.R(0.5), s2.L(0.5)])
    d.t(
        32.5,
        38.0,
        "stage 3: ten 32-bit segments, each adds its part plus the carry the segment below produced a clock earlier",
        size=FS_S - 1.0,
        va="center",
    )
    # segments, MSB on the left
    N = 10
    sw, gap = 5.4, 0.85
    x0 = 1.0
    segs = []
    for k in range(N):
        s = N - 1 - k
        x = x0 + k * (sw + gap)
        b = d.reg(x, 26.0, sw, 4.0, f"seg[{s}]", size=FS_S - 1.0)
        segs.append((s, b))
        d.op(x + sw / 2, 32.6, "+", r=0.85, size=FS_S + 1)
        d.wire([(x + sw / 2, 31.75), (x + sw / 2, 30.0)])
        if s < N - 1:
            pass
    # carry flip-flops between segments: carry out of seg[s] goes into the adder of seg[s+1]
    for k in range(1, N):
        N - k  # segment to the left gets the carry
        bl = segs[k - 1][1]
        br = segs[k][1]
        cx = (bl.x2 + br.x) / 2
        d.reg(cx - 0.35, 23.0, 0.7, 1.4, None, clock=False)
        d.wire([(br.cx, br.y), (br.cx, 22.2), (cx, 22.2), (cx, 23.0)], arrow=False)
        d.wire([(cx, 24.4), (cx, 34.2), (bl.x + sw / 2 + 0.6, 34.2), (bl.x + sw / 2 + 0.6, 33.2)])
    d.t(
        32.5,
        20.6,
        "cy[s]: one carry flip-flop per segment; a carry climbs one segment per clock, so a new term can enter "
        "every clock",
        size=FS_S - 1.3,
        va="top",
        color=MUTED,
    )
    d.wire([s2.B(0.5), (49.0, 35.6)], arrow=False, dots=[(49.0, 35.6)])
    d.wire([(segs[0][1].x + sw / 2 - 0.6, 35.6), (segs[-1][1].x + sw / 2 - 0.6, 35.6)], arrow=False)
    for _, b in segs:
        d.wire([(b.x + sw / 2 - 0.6, 35.6), (b.x + sw / 2 - 0.6, 33.3)])
    # finish sequence
    d.t(0.4, 17.0, "After finish (fixed length, LAT_FINISH = 29 clocks):", size=FS_S + 0.2, ha="left", weight="bold")
    steps = [
        ("SETTLE", "2 + N clocks:\nthe last term lands,\nthen every carry\nreaches the top"),
        (
            "SCAN",
            "read segments low →\nhigh through one\n32-bit port; take the\nmagnitude (sign =\ntop bit); keep the "
            "top\ntwo nonzero + sticky",
        ),
        ("NORM1–3", "leading 1, shift to\nthe top, round_pre,\nround_post: rounded\nonce; ∞/NaN from\nthe seen_* bits"),
        ("DONE", "out_valid pulse,\nresult and flags"),
    ]
    x = 1.0
    prev = None
    for name, txt in steps:
        w = 15.0 if name != "DONE" else 11.0
        b = d.box(x, 4.4, w, 10.0, None)
        d.t(x + w / 2, 13.2, name, size=FS_S, weight="bold")
        d.t(x + w / 2, 11.6, txt, size=FS_S - 1.3, va="top")
        if prev:
            d.wire([prev.R(0.5), b.L(0.5)])
        prev = b
        x += w + 1.8
    return d


# =====================================================================
# Host software
# =====================================================================
@figure("host_software")
def fig_host():
    d = Diagram(65, 70, crumb="host: sw/mathaccel, native/rust\nPython 3.11; Rust framing through PyO3", hl={"host"})
    X, W = 2.0, 42.0
    lay = [
        (
            "mathaccel chat  (agent/repl.py)",
            "type a request; :why, :port, :help; Enter runs a shown operation",
            61.6,
            5.0,
        ),
        ("translate  (agent/translate.py)", None, 37.0, 22.0),
        (
            "execute  (agent/execute.py)",
            "constant formula: FPU ops one at a time, each checked bit for bit\nagainst the model; everything "
            "else: the calc tools; times each part",
            29.2,
            5.6,
        ),
        (
            "calc.py  +  compiler/",
            "integrate_nd, line_integral, surface_flux, grad, div, curl_at,\nroot_find → SymPy → sympy_to_evu "
            "(CSE, lowering, dead code,\nregister allocation), quadrature tables, evu_isa image",
            19.4,
            7.4,
        ),
        ("driver/device.py", "commands, retries, transfer sizes; RUN on the EVU sent once", 12.4, 4.8),
        ("framing  +  transport", "CRC-16, COBS (Python, or Rust native); serial, UDP or model", 5.6, 4.8),
    ]
    bx = []
    for title, sub, y, h in lay:
        if sub:
            bx.append(d.box(X, y, W, h, title, sub=sub, subsize=FS_S - 1.1, size=FS_S + 0.3))
        else:
            bx.append(d.box(X, y, W, h, None))
    tr = bx[1]
    d.t(X + W / 2, tr.y2 - 1.0, "translate  (agent/translate.py)", size=FS_S + 0.3, weight="bold")
    steps = [
        ("normalize", "words, numbers, unit words, spoken math"),
        ("refusal rule", "solve, derive, explain → refuse (runs first)"),
        ("intent", "8 operations or out of scope; MiniLM-L6\nencoder + logistic-regression head, or keywords"),
        ("spoken_math", "fixed rules read formula, variables,\nlimits, points as separate fields"),
        ("checks, decide", "no number you didn't type; ask before\nrunning when unsure or a word went unused"),
    ]
    y = tr.y2 - 2.6
    for name, txt in steps:
        b = d.box(X + 1.2, y - 3.2, W - 2.4, 3.2, None, fill=SHADE)
        d.t(X + 2.0, y - 1.6, name, size=FS_S - 0.6, weight="bold", ha="left")
        d.t(X + 13.0, y - 1.6, txt, size=FS_S - 1.4, ha="left")
        y -= 3.8
    for a, b in pairwise(bx):
        d.wire([a.B(0.5), b.T(0.5)])
    # board
    brd = d.box(
        X,
        -0.8,
        W,
        3.0,
        "FPGA board (UART COM port or UDP 192.168.10.2:50000)",
        ls=(0, (3, 2)),
        size=FS_S,
        weight="normal",
    )
    d.wire([bx[-1].B(0.5), brd.T(0.5)], start=True)
    # side: references and tools
    rx = 47.0
    d.box(
        rx,
        39.0,
        17.0,
        27.6,
        "reference models",
        sub=(
            "fp32ref.py: exact rationals\nfp_ref.c (DPI and host)\ncordic_model.py,\ncordic_ref.c\nevu_model.py, "
            "evu_ref.c\ndriver/model.py:\nmemory and cycles\nmpref.py, ulp.py:\nmpmath, 256 bits\n"
            "net/board_model.py"
        ),
        subsize=FS_S - 1.2,
        size=FS_S + 0.2,
    )
    d.box(
        rx,
        19.4,
        17.0,
        16.4,
        "tools/",
        sub=(
            "gen_spec.py: accel.toml\n→ HDL + Python\ngen_cordic.py: tables\nchat_board.py: runs\nphrases on the "
            "board,\nchecks clocks against\nthe model"
        ),
        subsize=FS_S - 1.2,
        size=FS_S + 0.2,
    )
    d.box(
        rx,
        5.6,
        17.0,
        11.0,
        "spec/accel.toml",
        sub="opcodes, status codes,\nkernel IDs, FPU ops,\nEVU fields, network\naddresses",
        subsize=FS_S - 1.2,
        size=FS_S + 0.2,
    )
    return d


# =====================================================================
# Symbols used in the figures
# =====================================================================
@figure("legend")
def fig_legend():
    d = Diagram(65, 30, header=False)
    f = FS_S - 0.6
    # row 1
    d.logic(1.0, 22.0, 9.0, 4.4, "logic", size=FS_S)
    d.t(5.5, 20.6, "combinational block", size=f, va="top")
    d.reg(13.0, 22.0, 9.0, 4.4, "register", size=FS_S)
    d.t(17.5, 20.6, "register (clock triangle)", size=f, va="top")
    d.mem(25.0, 22.0, 9.0, 4.4, "memory", size=FS_S)
    d.t(29.5, 20.6, "RAM, ROM or buffer", size=f, va="top")
    d.box(37.0, 22.0, 9.0, 4.4, "off-chip", size=FS_S, ls=(0, (3, 2)), weight="normal")
    d.t(41.5, 20.6, "outside this block", size=f, va="top")
    ins, out, sel = d.mux(51.0, 21.6, 2.6, 5.4, labels=("0", "1"))
    d.wire([(49.0, ins[0][1]), ins[0]])
    d.wire([(49.0, ins[1][1]), ins[1]])
    d.wire([out, (56.0, out[1])])
    d.cwire([(sel[0], 19.8), sel])
    d.t(58.6, 24.3, "multiplexer;\nblue: select", size=f, ha="left")
    # row 2
    d.wire([(1.0, 13.0), (9.0, 13.0)], bus=32, bus_t=0.45)
    d.t(5.0, 10.8, "data wire, 32 bits wide", size=f, va="top")
    d.cwire([(13.0, 13.0), (21.0, 13.0)])
    d.t(17.0, 10.8, "control signal", size=f, va="top")
    d.wire([(25.0, 13.0), (33.0, 13.0)], hops=[(29.0, 13.0)])
    d.wire([(29.0, 10.6), (29.0, 15.4)], arrow=False)
    d.t(29.0, 10.0, "wires crossing,\nnot connected", size=f, va="top")
    d.wire([(37.0, 13.0), (45.0, 13.0)], dots=[(41.0, 13.0)])
    d.wire([(41.0, 13.0), (41.0, 10.8)], arrow=False)
    d.t(43.6, 10.6, "joined (dot)", size=f, va="top", ha="left")
    d.pipereg(53.0, 9.6, 16.4, None, w=0.8)
    d.wire([(49.0, 13.0), (57.0, 13.0)])
    d.t(58.0, 13.0, "pipeline\nregister", size=f, ha="left")
    # row 3
    d.op(5.0, 4.0, "+", r=1.3)
    d.t(8.0, 4.0, "arithmetic\noperator", size=f, ha="left")
    d.state(19.0, 4.0, "S", r=1.8)
    d.t(22.0, 4.0, "state of a\nstate machine", size=f, ha="left")
    d.ax.add_patch(Rectangle((32.0, 2.0), 8.0, 4.0, fc=HI, ec=INK, lw=0.7, zorder=3))
    d.t(36.0, 4.0, "this block", size=f, weight="bold")
    d.t(41.0, 4.0, "highlight in each figure's\nlocator map (top right)", size=f, ha="left")
    return d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--check", action="store_true", help="report labels that touch lines or each other")
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    total = 0
    for name, fn in FIGURES.items():
        if a.only and name not in a.only:
            continue
        d = fn()
        if a.check:
            from archdraw import check_layout

            issues = check_layout(d)
            total += len(issues)
            for s, why, b in issues:
                print(f"  {name}: {s[:40]!r} at ({b[0]:.1f}, {b[1]:.1f}) {why}")
        d.save(str(out / name))
        print("wrote", name)
    if a.check:
        print("layout issues:", total)


if __name__ == "__main__":
    main()
