"""The compact text forms for limits, points and grids, shared by the CLI and chat.

`mathaccel calc` and `mathaccel chat` read "x=0:2*pi", "1,2,3" and "0:1:11"
the same way because both call these functions. Each one takes the expression
parser as an argument: the CLI passes SymPy's own sympify, and chat passes its
restricted parser (spoken_math.parse_math), which can't reach SymPy's solvers.

Bad input raises SyntaxRequestError, a ValueError. The CLI turns that into an
exit message, and chat prints it and waits for the next request.
"""

# I keep these small and free of argparse, so the same rules work for a
# command line and for a sentence that spoken_math has already taken apart.

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
import sympy as sp

Parser = Callable[[str], sp.Expr]


class SyntaxRequestError(ValueError):
    """Text that doesn't have the shape a limit, point or grid needs."""


def parse_expr(text: str, parse: Parser = sp.sympify):
    """Parse an expression or a parenthesised vector, such as "(-y, x, 0)"."""
    parsed = parse(text)
    # A vector comes back as a tuple, so the calc tools can tell it from a scalar.
    return tuple(parsed) if isinstance(parsed, (tuple, sp.Tuple)) else parsed


def parse_limit(text: str, parse: Parser = sp.sympify) -> tuple:
    """Parse 'x=0:2*pi' into (symbol, low, high). Limits may use other variables."""
    name, sep, span = text.partition("=")
    low, colon, high = span.partition(":")
    if not (sep and colon):
        raise SyntaxRequestError(f"a limit looks like x=0:1, not {text!r}")
    return sp.Symbol(name.strip()), parse(low), parse(high)


def default_coords(field, names: Sequence[str] | None = None) -> list[sp.Symbol]:
    """The coordinates: the names given, or else x, y, z as far as the expression uses them.

    A vector's length sets the count, so (-y, x) means x and y even though
    neither component uses all of them. A scalar uses x up to the last of x, y, z
    that appears: x**2*z still means three coordinates.
    """
    if names:
        return [sp.Symbol(n) for n in names]
    if isinstance(field, tuple):
        return [sp.Symbol(n) for n in "xyz"[:len(field)]]
    used = sorted(s.name for s in sp.sympify(field).free_symbols)
    count = max(("xyz".index(n) + 1 for n in used if n in "xyz"), default=1)
    return [sp.Symbol(n) for n in "xyz"[:count]]


def _number(text: str, parse: Parser) -> float:
    """One coordinate value, such as "2*pi", as a float."""
    value = parse(text)
    # A point has to be a plain number. A leftover symbol means a name was
    # never given a value, and float() would only say "can't convert".
    if getattr(value, "free_symbols", None):
        raise SyntaxRequestError(f"{text!r} isn't a number")
    return float(value)


def parse_points(texts: Sequence[str], count: int, parse: Parser = sp.sympify) -> list[list[float]]:
    """Points written as "1,2,3", each needing count values."""
    points = [[_number(v, parse) for v in p.split(",")] for p in texts]
    if any(len(p) != count for p in points):
        raise SyntaxRequestError(f"each point needs {count} values")
    return points


def parse_grid(texts: Sequence[str], parse: Parser = sp.sympify) -> list[np.ndarray]:
    """One "low:high:n" per axis, as evenly spaced values that include both ends."""
    axes = []
    for text in texts:
        parts = text.split(":")
        if len(parts) != 3:
            raise SyntaxRequestError(f"a grid axis looks like 0:1:11, not {text!r}")
        low, high, n = parts
        axes.append(np.linspace(_number(low, parse), _number(high, parse), int(n)))
    return axes
