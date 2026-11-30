"""The explicit operation a sentence turned into.

A Request holds everything execute.py needs and nothing it has to guess:
the intent, the formula, and its limits, point, grid, curve, surface or bracket.
explicit() prints it the way it will run, and that line is shown before every
result, so I can always check what the board was actually asked to do.
"""

# I keep the formula twice: expr is SymPy's normal form, which the calc tools
# take, and literal is the unevaluated form, which keeps 5/9 as a division and
# is what the constant path lowers into FPU ops.

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import sympy as sp


def _show(value) -> str:
    """A formula or vector as text, with ** for powers like the CLI uses."""
    if isinstance(value, tuple):
        return "(" + ", ".join(_show(v) for v in value) + ")"
    return str(value)


def _show_limit(limit: tuple) -> str:
    var, low, high = limit
    return f"{var}={low}:{high}"


@dataclass
class Request:
    """One operation, fully spelled out."""
    intent: str
    text: str
    expr: Any = None
    literal: Any = None
    coords: list[sp.Symbol] = field(default_factory=list)
    limits: list[tuple] = field(default_factory=list)
    at: list[list[float]] | None = None
    grid: list[np.ndarray] | None = None
    grid_text: list[str] = field(default_factory=list)
    curve: tuple | None = None
    surface: tuple | None = None
    bracket: tuple | None = None
    method: str = "bisect"
    options: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def constant(self) -> bool:
        """A formula with no variables, which runs op by op on the FPU kernel."""
        return (self.intent == "evaluate" and not isinstance(self.expr, tuple)
                and not sp.sympify(self.expr).free_symbols)

    def steps(self):
        """The FPU ops for a constant formula (empty for anything else)."""
        from mathaccel.agent.constant import lower
        return lower(self.literal) if self.constant else []

    def _where(self) -> str:
        if self.grid is not None:
            return "grid=[" + ", ".join(self.grid_text) + "]"
        point = ", ".join(f"{v:g}" for v in self.at[0]) if self.at else ""
        return f"at=({point})"

    def _options(self) -> str:
        return "".join(f", {k}={v}" for k, v in self.options.items())

    def explicit(self) -> str:
        """The operation exactly as it will run, on one line per step."""
        coords = "[" + ", ".join(map(str, self.coords)) + "]"
        if self.constant:
            steps = self.steps()
            if len(steps) == 1:
                return str(steps[0])
            return "; ".join(f"t{i + 1} = {s}" for i, s in enumerate(steps))
        if self.intent == "evaluate":
            return f"map_eval({_show(self.expr)}, {coords}, {self._where()})"
        if self.intent == "integrate":
            limits = ", ".join(_show_limit(lim) for lim in self.limits)
            return f"integrate_nd({_show(self.expr)}, [{limits}]{self._options()})"
        if self.intent == "line":
            return (f"line_integral({_show(self.expr)}, curve={_show(self.curve)}, "
                    f"{_show_limit(self.limits[0])}{self._options()})")
        if self.intent == "flux":
            return (f"surface_flux({_show(self.expr)}, surface={_show(self.surface)}, "
                    f"{_show_limit(self.limits[0])}, {_show_limit(self.limits[1])}{self._options()})")
        if self.intent in ("grad", "div", "curl"):
            name = {"grad": "grad", "div": "div", "curl": "curl_at"}[self.intent]
            return f"{name}({_show(self.expr)}, {coords}, {self._where()})"
        if self.intent == "root":
            var, a, b = self.bracket
            where = f"bracket={var}={a:g}:{b:g}" if b is not None else f"start={var}={a:g}"
            return f"root_find({_show(self.expr)}, {var}, {where}, method={self.method})"
        raise ValueError(f"unknown intent {self.intent}")
