"""`mathaccel chat`: type a request, see the explicit operation, get the board's answer.

Each answer prints the operation first, then the result with its flags, then
the time split. A request that isn't clear enough shows its operation and the
reason, and waits: Enter runs it, n drops it. A request for a solution or an
explanation is refused.

Commands start with a colon: :why shows how the last sentence was read,
:port COM5 or :port udp:192.168.10.2 switches device, :help, :quit.
"""

# I pass the input and output functions in, so the tests can drive the whole
# loop with a list of lines instead of a keyboard.

from __future__ import annotations

from collections.abc import Callable

from mathaccel import calc
from mathaccel.agent.execute import MismatchError, describe, execute, flag_names
from mathaccel.agent.intent import default_scorer
from mathaccel.agent.translate import Translation, translate
from mathaccel.compiler.evu_isa import EvuError
from mathaccel.driver.device import DeviceTimeout, RunTooLong, connect
from mathaccel.driver.protocol import DeviceError

HELP = """Type a request in words or symbols. Examples:
  5 divided by 9                       square root of 2
  sine of 30 degrees                   4.7 kOhm times 10 mA
  x squared times sine of y at x = 1, y = 2
  integrate x times y for x from 0 to 1 and y from 0 to 2
  line integral of (-y, x) along (cos t, sin t) for t from 0 to 2 pi
  gradient of x squared y at (1, 2)    root of cos x - x between 0 and 1
I only run the operation you spell out; I don't solve, derive or explain.
Commands: :why  :port <name>  :help  :quit"""

REFUSAL = ("I only run operations you spell out, and I don't solve, derive or explain. "
           "Ask for a specific calculation, like 'integrate x squared for x from 0 to 1'.")

# Everything a run can raise that is the request's fault, not a bug.
_RUN_ERRORS = (calc.NumericalError, calc.RootError, EvuError, RunTooLong, MismatchError, ValueError)

# What the board or the link can raise. Neither is the request's fault, and
# neither should end the session: I say what to check and keep the prompt, so
# :port can reconnect once the board answers again (E-82).
BOARD_SILENT = ("the board didn't answer. Check it's still programmed (it forgets on power-off) and the "
                "Ethernet cable is in, then type ':port {port}' to reconnect, or ':port sim' to keep going.")


def why(t: Translation) -> str:
    """How the last sentence was read, step by step."""
    lines = [f"typed:      {t.typed}"]
    if t.normalized:
        lines.append(f"normalized: {t.normalized.text}")
        lines += [f"  {c}" for c in t.normalized.conversions + t.normalized.corrections]
    if t.intent:
        lines.append(f"intent:     {t.intent}")
    lines += [f"parsed:     {s}" for s in t.slots_used]
    if t.request:
        lines.append(f"operation:  {t.request.explicit()}")
    if t.error:
        lines.append(f"error:      {t.error}")
    lines += [f"ask first:  {r}" for r in t.reasons]
    lines.append(f"took {t.seconds * 1e3:.2f} ms")
    return "\n".join(lines)


def show_result(outcome) -> list[str]:
    """The result lines. A constant shows its value, bits and flags like `mathaccel fp`."""
    if outcome.steps:
        lines = [f"  {s.step} = {describe(s.bits)}  flags {flag_names(s.flags)}" for s in outcome.steps[:-1]]
        last = outcome.steps[-1]
        lines.append(f"  = {describe(last.bits)}  flags {flag_names(last.flags)}")
        problems = outcome.result.problems
        if problems:
            lines.append("  " + "; ".join(problems))
        return lines
    return ["  " + line for line in str(outcome.result).splitlines()]


def run(port: str | None = "sim", input_fn: Callable[[str], str] = input, out: Callable[[str], None] = print,
        scorer=None) -> None:
    """The prompt loop. One connection stays open until :quit or end of input."""
    dev = connect(port)
    # The classifier's encoder takes a few seconds to load, so I load it now
    # rather than on the first request, which would then look slow.
    scorer = scorer or default_scorer()
    out(f"mathaccel chat on {port or 'sim'}, intents by {scorer.source}. :help for examples, :quit to leave.")
    last: Translation | None = None
    try:
        while True:
            try:
                line = input_fn("math> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not line:
                continue
            if line in (":quit", ":q", "quit", "exit"):
                break
            if line == ":help":
                out(HELP)
                continue
            if line == ":why":
                out(why(last) if last else "nothing yet")
                continue
            if line.startswith(":port"):
                name = line.split(maxsplit=1)[1] if " " in line else "sim"
                try:
                    new = connect(name)
                except Exception as e:  # noqa: BLE001 - a bad port name leaves the old device in use
                    out(f"can't open {name}: {e}")
                    continue
                dev.close()
                dev, port = new, name
                out(f"now on {name}")
                continue
            last = translate(line, scorer)
            try:
                _answer(dev, last, input_fn, out)
            except DeviceTimeout:
                out("  " + BOARD_SILENT.format(port=port))
            except DeviceError as e:
                out(f"  the board refused the command: {e}")
    finally:
        dev.close()


def _answer(dev, t: Translation, input_fn, out) -> None:
    """Print the operation, ask if needed, run it, print the result and timing."""
    if t.refused:
        # A refusal with a hint was an operation missing its limits or point.
        out(t.hint or REFUSAL)
        return
    if not t.runnable:
        out(f"can't read that: {t.error}")
        return
    out(f"  {t.request.explicit()}")
    for c in t.normalized.unit_conversions:
        out(f"  unit: {c}")
    if t.needs_confirm:
        for r in t.reasons:
            out(f"  check: {r}")
        try:
            answer = input_fn("  run it? [Enter = yes, n = no] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = "n"
        if answer.startswith("n"):
            out("  not run")
            return
    try:
        outcome = execute(dev, t.request)
    except _RUN_ERRORS as e:
        out(f"  failed: {e}")
        return
    for line in show_result(outcome):
        out(line)
    out(f"  {outcome.timing(t.seconds)}")
