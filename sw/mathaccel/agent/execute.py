"""Run a Request on a device and time it.

A constant formula runs one FPU op at a time on the FPU kernel, and each
result is checked bit for bit against the model, the same as `mathaccel fp`.
Everything else goes to the calc tools, which already return results that
carry their flags.

The timing splits a request into the time the board's kernels were busy
(from their cycle counts) and everything else: the link, the host's compiling
and the driver.
"""

# I time the call from outside as well, because the calc tools' own wall times
# leave out some of the setup.

from __future__ import annotations

import struct
import time
from dataclasses import dataclass, field

from mathaccel import calc
from mathaccel._generated import spec
from mathaccel._generated.spec import FpuFlag
from mathaccel.agent.constant import Step
from mathaccel.agent.request import Request
from mathaccel.driver.device import Device
from mathaccel.driver.model import fpu_evaluate


class MismatchError(RuntimeError):
    """The board's answer for one op differs from the model's."""


@dataclass
class StepResult:
    """One FPU op as it ran."""
    step: Step
    a: int
    b: int
    bits: int
    flags: int
    cycles: int


@dataclass
class Outcome:
    """A result and how long it took."""
    result: object
    wall_seconds: float
    kernel_seconds: float
    steps: list[StepResult] = field(default_factory=list)

    def timing(self, translate_seconds: float) -> str:
        """translate | link and host | kernel, the split README asks me to measure."""
        other = max(self.wall_seconds - self.kernel_seconds, 0.0)
        return (f"translate {translate_seconds * 1e3:.2f} ms | link + host {other * 1e3:.2f} ms | "
                f"kernel {self.kernel_seconds * 1e6:.2f} us")


def flag_names(flags: int) -> str:
    return "|".join(f.name for f in FpuFlag if flags & f) or "-"


def describe(bits: int) -> str:
    return f"{struct.unpack('<f', struct.pack('<I', bits))[0]:.9g} (0x{bits:08X})"


def run_steps(dev: Device, steps: list[Step]) -> tuple[calc.Scalar, list[StepResult]]:
    """Run each op on the FPU kernel, feeding earlier results into later ones."""
    done: list[StepResult] = []

    def bits(operand) -> int:
        if operand is None:
            return 0
        return done[operand.step].bits if operand.step is not None else operand.bits

    aux = 0
    for step in steps:
        a, b = bits(step.a), bits(step.b)
        res, fl, run = dev.fpu(step.op, [a], [b] if step.b is not None else None)
        got = (int(res[0]), int(fl[0]))
        expected = fpu_evaluate(step.op, a, b)
        if got != expected:
            raise MismatchError(f"{step}: board gave 0x{got[0]:08X} {flag_names(got[1])}, "
                                f"model says 0x{expected[0]:08X} {flag_names(expected[1])}")
        done.append(StepResult(step, a, b, got[0], got[1], run.cycles))
        aux |= got[1]
    last = done[-1]
    # flags are the last op's; aux keeps every op's, so a flag from an earlier
    # step still shows even if the final value looks fine.
    return calc.Scalar(last.bits, last.flags, aux), done


def execute(dev: Device, req: Request) -> Outcome:
    """Run the request and return its result with the time split."""
    start = time.perf_counter()
    steps: list[StepResult] = []
    if req.constant:
        result, steps = run_steps(dev, req.steps())
        kernel = sum(s.cycles for s in steps) / spec.CLK_HZ
        return Outcome(result, time.perf_counter() - start, kernel, steps)
    where = {"grid": req.grid} if req.grid is not None else {"at": req.at}
    exprs = list(req.expr) if isinstance(req.expr, tuple) else [req.expr]
    if req.intent == "evaluate":
        result = calc.map_eval(dev, exprs, req.coords, **where)
    elif req.intent == "integrate":
        result = calc.integrate_nd(dev, req.expr, req.limits, **req.options)
    elif req.intent == "line":
        result = calc.line_integral(dev, req.expr, req.curve, req.limits[0], **req.options)
    elif req.intent == "flux":
        result = calc.surface_flux(dev, req.expr, req.surface, req.limits[0], req.limits[1], **req.options)
    elif req.intent in ("grad", "div", "curl"):
        tool = {"grad": calc.grad, "div": calc.div, "curl": calc.curl_at}[req.intent]
        result = tool(dev, req.expr, req.coords, **where)
    elif req.intent == "root":
        var, a, b = req.bracket
        result = calc.root_find(dev, req.expr, var, a, b, method=req.method)
    else:
        raise ValueError(f"unknown intent {req.intent}")
    wall = time.perf_counter() - start
    # Integral reports its kernel time in seconds; the others report cycles.
    kernel = getattr(result, "seconds", None)
    if kernel is None:
        kernel = getattr(result, "cycles", 0) / spec.CLK_HZ
    return Outcome(result, wall, kernel, steps)
