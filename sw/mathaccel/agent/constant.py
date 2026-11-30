"""Lower a formula with no variables into FPU ops that run one at a time on the board.

The expression compiler folds constant subexpressions on the laptop (exactly,
then rounded once), which is right inside an integrand but would mean the board
never computes "5 divided by 9" at all. So here every typed number becomes its
own named input before lowering, and the compiler's own rules turn the formula
into ops: DIV instead of a multiply by a reciprocal, SUB instead of adding a
negative, square-and-multiply for whole powers.

Exponents that are whole numbers or halves stay as they are, because they
choose which ops run (x**2 is one MUL), and a -1 that only negates stays too.
Every other number, pi and e included, is an input rounded once to fp32, the
same as `mathaccel fp` does with its operands.
"""

# I reuse the compiler's _Builder rather than writing a second lowering, so a
# constant formula and the same formula inside an integral become the same ops.

from __future__ import annotations

import struct
from dataclasses import dataclass

import sympy as sp

from mathaccel._generated.spec import FpuOp
from mathaccel.compiler.evu_isa import OP_LOAD
from mathaccel.compiler.sympy_to_evu import _Builder, _Const, fp32_of


@dataclass(frozen=True)
class Operand:
    """An input to one op: a typed number (shown as typed), a constant the
    lowering added (like the 1 in 1/x), or the result of an earlier step."""
    bits: int | None = None
    text: str = ""
    step: int | None = None

    def __str__(self) -> str:
        return f"t{self.step + 1}" if self.step is not None else self.text


@dataclass(frozen=True)
class Step:
    """One FPU op. b is None for a one-input op such as SQRT."""
    op: FpuOp
    a: Operand
    b: Operand | None = None

    def __str__(self) -> str:
        args = str(self.a) if self.b is None else f"{self.a}, {self.b}"
        return f"{self.op.name}({args})"


def _f32_text(bits: int) -> str:
    """A constant's fp32 value, written short: 1, -1, 0.5."""
    return f"{struct.unpack('<f', struct.pack('<I', bits))[0]:.9g}"


def _keeps_exponent(power: sp.Expr) -> bool:
    """Whole and half powers pick the ops (MUL, SQRT), so they aren't inputs."""
    return power.is_Integer or (power.is_Rational and power.q == 2)


def _folded(power: sp.Expr) -> sp.Expr:
    """An exponent made only of whole numbers, folded exactly (1/2 -> Rational(1, 2)); anything else as is."""
    if all(a.is_Integer for a in sp.preorder_traversal(power) if isinstance(a, sp.Number)) \
            and not power.free_symbols and not power.atoms(sp.NumberSymbol):
        return sp.nsimplify(sp.sympify(str(power)))
    # A typed 0.5 or 1.5 is a half power too: "5 to the power of 0.5" is SQRT(5),
    # not exp(0.5 * ln(5)) (milestone 7e, E-97).
    if isinstance(power, sp.Float) and float(2 * power).is_integer():
        return sp.Rational(int(2 * power), 2)
    return power


def _name_inputs(expr: sp.Expr, inputs: list[tuple[sp.Symbol, sp.Expr]]) -> sp.Expr:
    """Copy the unevaluated tree with every typed number swapped for its own symbol.

    Each occurrence gets a new symbol, even when two numbers are equal, so
    2 + 2 stays an ADD of two inputs instead of becoming 2 times one input.
    """
    if isinstance(expr, sp.Number) or isinstance(expr, sp.NumberSymbol) or expr is sp.E:
        if expr == -1:
            return expr
        sym = sp.Symbol(f"_in{len(inputs)}")
        inputs.append((sym, expr))
        return sym
    if not expr.args:
        return expr
    if isinstance(expr, sp.Pow) and _keeps_exponent(expr.exp):
        return sp.Pow(_name_inputs(expr.base, inputs), expr.exp, evaluate=False)
    if isinstance(expr, sp.Pow) and expr.base is not sp.E and _keeps_exponent(_folded(expr.exp)):
        # "2 to the 1/2 power": the typed 1/2 is still a half, so this is SQRT,
        # not exp(ln(2)/2) (milestone 7, like E-85).
        return sp.Pow(_name_inputs(expr.base, inputs), _folded(expr.exp), evaluate=False)
    if isinstance(expr, sp.Pow) and expr.base is sp.E:
        # "e to the 0.5" is EXP(0.5). Naming e as an input first would make it
        # a general power, exp(0.5 * ln(e)), with two extra roundings (E-85).
        return sp.exp(_name_inputs(expr.exp, inputs), evaluate=False)
    args = [_name_inputs(a, inputs) for a in expr.args]
    return expr.func(*args, evaluate=False)


def lower(literal: sp.Expr) -> list[Step]:
    """The ops for a constant formula, in the order they have to run."""
    inputs: list[tuple[sp.Symbol, sp.Expr]] = []
    named = _name_inputs(literal, inputs)
    b = _Builder({sym: i for i, (sym, _) in enumerate(inputs)})
    out = b.lower(named)
    if isinstance(out, _Const):
        # Only possible for a lone -1, which is a number with nothing to compute.
        raise ValueError("there's nothing to compute: the formula is a single number")
    # Map each builder value to an operand: a LOAD is a typed number, any other
    # op is a step that runs on the board.
    operands: dict[int, Operand] = {}
    steps: list[Step] = []
    for index, op in enumerate(b.ops):
        if op.op == OP_LOAD:
            value = inputs[op.table][1]
            operands[index] = Operand(fp32_of(value), _input_text(value))
            continue

        def operand(v) -> Operand | None:
            if v is None:
                return None
            if isinstance(v, _Const):
                bits = b.constants[v.index]
                return Operand(bits, _f32_text(bits))
            return operands[v]

        steps.append(Step(FpuOp(op.op), operand(op.a), operand(op.b)))
        operands[index] = Operand(step=len(steps) - 1)
    if out not in operands or operands[out].step is None:
        raise ValueError("there's nothing to compute: the formula is a single number")
    return steps


def _input_text(value: sp.Expr) -> str:
    """How a typed number is shown: as written for integers and pi, short for decimals."""
    if isinstance(value, sp.Float):
        return f"{float(value):.10g}"
    return "e" if value is sp.E else str(value)
