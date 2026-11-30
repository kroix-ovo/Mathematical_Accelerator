"""The phase 5 rules path: sentences to explicit operations, run on the simulated board.

These check the three promises the translator makes: it reads what I typed
and nothing else, it can't reach SymPy's solvers, and it asks before running
anything it had to guess about. Answers are checked against the model or a
closed form, not against the translator's own output.
"""

# I group the tests by step (normalize, parse, lower, translate, run, chat) so
# a failure points at the step that broke.

from __future__ import annotations

import math
import re

import pytest
import sympy as sp

from mathaccel import cli
from mathaccel._generated.spec import FpuOp
from mathaccel.agent import repl
from mathaccel.agent.constant import lower
from mathaccel.agent.execute import execute
from mathaccel.agent.intent import KeywordIntent
from mathaccel.agent.normalize import UnitError, normalize
from mathaccel.agent.spoken_math import ReadError, parse_math
from mathaccel.agent.translate import MISSING, new_numbers, translate
from mathaccel.driver.device import connect
from mathaccel.driver.model import fpu_evaluate
from mathaccel.ulp import f32_bits


@pytest.fixture(autouse=True)
def keyword_intents(monkeypatch):
    # These tests are about the rules, so they pin the milestone 1 keyword
    # scorer. test_agent_intent.py covers the classifier.
    monkeypatch.setenv("MATHACCEL_INTENT", "keywords")


@pytest.fixture
def dev():
    with connect("sim") as d:
        yield d


# ---- normalize ------------------------------------------------------------------

@pytest.mark.parametrize("typed, text", [
    ("five divided by nine", "5 divided by 9"),
    ("two point five times x", "2.5 times x"),
    ("one hundred and five plus twenty three", "105 plus 23"),
    ("x between one and two", "x between 1 and 2"),  # "and" between two numbers splits them
    ("two thousand three", "2003"),
    ("three quarters of x", "(3/4) of x"),
    ("x to the third power", "x to the 3"),          # a power, not a third
    ("What is 4 plus 4?", "what is 4 plus 4"),
    ("the zero of x minus 1", "the zero of x minus 1"),  # names a root, not the number 0
    ("Five Divided By Nine", "5 divided by 9"),
    ("sine of thirty degrees", "sine of (30*pi/180)"),   # number words before units
])
def test_number_words(typed, text):
    assert normalize(typed).text == text


@pytest.mark.parametrize("typed, text", [
    ("sine of 30 degrees", "sine of (30*pi/180)"),
    ("4.7 kOhm", "4.7e3"),
    ("4.7 kilo-ohms", "4.7e3"),
    ("10 mA", "10e-3"),
    ("3 GHz", "3e9"),
    ("5 volts", "5"),
    ("20 dB voltage", "(10**(20/20))"),
    ("-3 dB power", "(10**(-3/10))"),
    ("10 dBm", "(10**(10/10)*10**(-3))"),
])
def test_units_become_visible_conversions(typed, text):
    n = normalize(typed)
    assert n.text == text
    assert n.unit_conversions, "every unit change has to be recorded so chat can print it"


def test_bare_db_is_refused():
    # 20 dB is 10x or 100x depending on what it measures; I won't guess.
    with pytest.raises(UnitError):
        normalize("what is 20 dB")


def test_single_letters_after_a_number_stay_variables():
    # "2 m" or "3 n" could be a variable, so only prefixed units convert.
    assert normalize("2 m plus 3 n").text == "2 m plus 3 n"


# ---- the restricted parser --------------------------------------------------------

@pytest.mark.parametrize("text", ["integrate(x, x)", "solve(x - 1)", "diff(x**2)", "please x", "xy"])
def test_parser_cannot_reach_sympy_tools(text):
    # SymPy's integrate, solve and diff aren't in the namespace, so these are
    # unknown words, never a calculation done on the laptop.
    with pytest.raises(ReadError):
        parse_math(text)


@pytest.mark.parametrize("text", ["__import__('os')", "x.func", "[1, 2]", "x; y", "lambda: 1"])
def test_parser_only_takes_arithmetic_characters(text):
    with pytest.raises(ReadError):
        parse_math(text)


def test_unevaluated_form_keeps_what_was_typed():
    # 5/9 must stay a division for the constant path, and 2 + 2 an addition.
    assert parse_math("5 / 9", evaluate=False) != sp.Rational(5, 9)
    assert sp.srepr(parse_math("2 + 2", evaluate=False)) == "Add(Integer(2), Integer(2))"


# ---- lowering constants to FPU ops -----------------------------------------------

@pytest.mark.parametrize("text, ops", [
    ("5 / 9", ["DIV(5, 9)"]),
    ("5 - 3", ["SUB(5, 3)"]),
    ("2 + 2", ["ADD(2, 2)"]),              # two inputs, not 2 times one
    ("2 + 3 * 4", ["MUL(3, 4)", "ADD(2, t1)"]),
    ("sqrt(2)", ["SQRT(2)"]),
    ("atan2(1, 2)", ["ATAN2(1, 2)"]),      # not rewritten to atan(1/2)
    ("1 / 0", ["DIV(1, 0)"]),
])
def test_constant_lowering(text, ops):
    assert [str(s) for s in lower(parse_math(text, evaluate=False))] == ops


def test_a_lone_number_has_nothing_to_compute():
    t = translate("what is 7")
    assert not t.runnable and "nothing to compute" in t.error


# ---- translate ----------------------------------------------------------------------

@pytest.mark.parametrize("typed, explicit", [
    ("five divided by nine", "DIV(5, 9)"),
    ("square root of 2", "SQRT(2)"),
    ("atan2 of 1 and 2", "ATAN2(1, 2)"),
    ("the max of 3 and 4", "MAX(3, 4)"),
    ("4.7 kOhm times 10 mA", "MUL(4700, 0.01)"),
    ("sine of 30 degrees", "t1 = MUL(30, pi); t2 = DIV(t1, 180); t3 = SIN(t2)"),
    ("x squared times sine of y at x = 1, y = 2", "map_eval(x**2*sin(y), [x, y], at=(1, 2))"),
    ("x**2 for x from 0 to 1 in 5 points", "map_eval(x**2, [x], grid=[x=0:1:5])"),
    ("integrate x times y for x from 0 to 1 and y from 0 to 2", "integrate_nd(x*y, [x=0:1, y=0:2])"),
    ("integrate x from 0 to 1", "integrate_nd(x, [x=0:1])"),
    ("the integral of e to the minus x squared dx from minus 3 to 3", "integrate_nd(exp(-x**2), [x=-3:3])"),
    ("integral of x y dy dx, y from 0 to x, x from 0 to 1", "integrate_nd(x*y, [y=0:x, x=0:1])"),
    ("integrate x squared for x from 0 to 1 with 4 panels", "integrate_nd(x**2, [x=0:1], panels=4)"),
    ("line integral of (-y, x) along (cos t, sin t) for t from 0 to 2 pi",
     "line_integral((-y, x), curve=(cos(t), sin(t)), t=0:2*pi)"),
    ("flux of (x, y, z) through the surface (sin u cos v, sin u sin v, cos u) for u from 0 to pi and v from 0 "
     "to 2 pi", "surface_flux((x, y, z), surface=(sin(u)*cos(v), sin(u)*sin(v), cos(u)), u=0:pi, v=0:2*pi)"),
    ("gradient of x squared y at (1, 2)", "grad(x**2*y, [x, y], at=(1, 2))"),
    ("divergence of (x, y, z) at (1, 2, 3)", "div((x, y, z), [x, y, z], at=(1, 2, 3))"),
    ("curl of (-y, x, 0) at x = 1, y = 2, z = 0", "curl_at((-y, x, 0), [x, y, z], at=(1, 2, 0))"),
    # With brackets: "cos x - x" now asks first, since 6c (the brackets are missing).
    ("root of cos(x) - x between 0 and 1", "root_find(-x + cos(x), x, bracket=x=0:1, method=bisect)"),
])
def test_sentences_become_explicit_operations(typed, explicit):
    t = translate(typed)
    assert t.runnable, t.error
    assert t.request.explicit() == explicit
    assert not t.reasons, "a clear sentence should run without asking"


@pytest.mark.parametrize("typed", ["solve problem 4 for me", "explain the divergence theorem",
                                   "how do i integrate x squared", "derive the formula for flux",
                                   "simplify x squared plus 2 x plus 1", "find the antiderivative of x"])
def test_requests_for_solutions_are_refused(typed):
    t = translate(typed)
    assert t.refused and not t.runnable


@pytest.mark.parametrize("typed, reason", [
    ("sqrt 2 * 3", "no parentheses"),                    # sqrt(2)*3 or sqrt(6)?
    ("sin 2x at x = 1", "no parentheses"),
    ("2k plus 1", "shorthand"),                           # 2 kilo, or 2 times k?
    ("find a root of cos x = x near 1", "difference of the two sides"),
    ("the gradient of x squared at 3 and integrate it", "not sure"),
])
def test_guesses_ask_before_running(typed, reason):
    t = translate(typed)
    if t.runnable:
        assert t.needs_confirm and any(reason in r for r in t.reasons), t.reasons
    else:
        # Refusing to read it at all is also acceptable; running it silently isn't.
        assert t.error


@pytest.mark.parametrize("typed", ["integrate x for x from 0 to", "x squared", "gradient of x y",
                                   "curl of (x, y) at (1, 2)", "evaluate erf of x at x = 1", "5 plus"])
def test_incomplete_requests_explain_what_is_missing(typed):
    t = translate(typed)
    assert not t.runnable and t.error


def test_unknown_words_are_left_out_but_asked_about():
    # "work out" is just a way of asking, so the operation is still clear,
    # but leaving words out is a guess and chat asks first.
    t = translate("could you work out 5/9")
    assert t.request.explicit() == "DIV(5, 9)"
    assert t.needs_confirm and any("work, out" in r for r in t.reasons)


def test_unsupported_functions_are_never_left_out():
    # Dropping erf would integrate a different function, so it stays an error.
    t = translate("integrate erf x for x from 0 to 1")
    assert not t.runnable and "erf" in t.error


def test_a_loose_number_is_never_multiplied_in():
    # E-69: "crosses zero" left a 0 behind, and x 0 read as x*0 changed the
    # formula silently. A number with no operator in front of it is an error.
    for text in ("x^3 - 2x - 5 0 at x = 2", "cos(x) 2 at x = 1", "5 0"):
        t = translate(text)
        assert not t.runnable and "no operator" in t.error, text
    # A function and its argument without brackets are still fine.
    assert translate("sqrt 2").request.explicit() == "SQRT(2)"
    assert translate("ln 10").request.explicit() == "LN(10)"


def test_crosses_zero_is_an_equation_not_a_factor():
    t = translate("find where x^3 - 2x - 5 crosses zero near 2")
    assert t.request.explicit() == "root_find(x**3 - 2*x - 5, x, start=x=2, method=newton)"


def test_equals_never_joins_two_sides_into_a_product():
    # E-71: "cos x equals x" became cos(x)*x once "equals" was dropped.
    t = translate("root of cos x equals x between 0 and 1")
    assert t.request.explicit() == "root_find(-x + cos(x), x, bracket=x=0:1, method=bisect)"
    assert t.needs_confirm
    assert not translate("x squared equals 4 at x = 2").runnable


def test_the_article_a_is_not_a_variable():
    # E-69: "make a table of" read a as a variable. Before a math word, or on
    # its own, a is still a variable.
    t = translate("make a table of x squared for x from 0 to 1 in 5 points")
    assert t.request.explicit() == "map_eval(x**2, [x], grid=[x=0:1:5])"
    assert translate("a x squared at a = 2, x = 1").request.explicit() == "map_eval(a*x**2, [a, x], at=(2, 1))"
    assert translate("a sin(x) at a = 2, x = 1").request.explicit() == "map_eval(a*sin(x), [a, x], at=(2, 1))"


def test_the_pronoun_i_is_not_a_variable():
    # E-72: "what do i get for" read i as a variable.
    t = translate("what do i get for x^2 sin(y) at (1, 2)")
    assert t.request.explicit() == "map_eval(x**2*sin(y), [x, y], at=(1, 2))"
    # On its own, i is still a variable.
    assert translate("i times x at i = 2, x = 1").request.explicit() == "map_eval(i*x, [i, x], at=(2, 1))"


def test_a_colon_after_words_is_punctuation():
    # E-72. Grid colons (x=0:1:5) are untouched.
    t = translate("line integral please: x*y along (t, t^2) for t from 0 to 1")
    assert t.request.explicit() == "line_integral(x*y, curve=(t, t**2), t=0:1)"
    assert translate("x^2 x=0:1:5").request.explicit() == "map_eval(x**2, [x], grid=[x=0:1:5])"


def test_a_trailing_zero_in_a_root_is_the_value_to_reach():
    # E-72: "where is f zero" left a loose 0 after the formula.
    t = translate("where is x^2 - 2 zero between 1 and 2")
    assert t.request.explicit() == "root_find(x**2 - 2, x, bracket=x=1:2, method=bisect)"


def test_a_named_root_variable_is_its_own_field():
    # E-73: "find x where" multiplied the x into the formula (x^2 - 2 became
    # x^3 - 2). The x is the root's variable field now, and only the
    # expression reaches the parser.
    t = translate("find x where x^2 - 2 is zero between 1 and 2")
    assert t.request.explicit() == "root_find(x**2 - 2, x, bracket=x=1:2, method=bisect)"
    t = translate("root of t such that cos(t) - t is 0 between 0 and 1")
    assert t.request.explicit() == "root_find(-t + cos(t), t, bracket=t=0:1, method=bisect)"
    # A named variable that the formula doesn't use is an error, not a guess.
    assert not translate("find y where x^2 - 2 is zero between 1 and 2").runnable


def test_math_in_two_places_is_an_error_not_a_product():
    # English between two pieces of math ends the formula. Neither joining
    # them nor dropping one is safe, so chat refuses to read it.
    for text in ("x squared banana y at x = 1, y = 2", "x at (1, 2) y", "evaluate x squared and also 3"):
        t = translate(text)
        assert not t.runnable and "more than one place" in t.error, text


@pytest.mark.parametrize("text", [
    "a + b a=2 b=3",            # the calc command's own style, no word in front
    "a + b at a=2 b=3",         # spaces instead of commas
    "a + b for a=2, b=3",
    "a + b, a=2, b=3",
    "a + b at a=2, b=3",
    "a + b with a=2 and b=3",
])
def test_assignments_with_or_without_an_intro_word(text):
    # Found by typing it in chat (E-77): only "at/where/when/with" plus commas used to work.
    t = translate(text)
    assert t.runnable and t.request.explicit() == "map_eval(a + b, [a, b], at=(2, 3))", (text, t.error)


def test_bare_assignments_only_count_at_the_end():
    # Without an intro word I only take "name = value" pairs at the very end,
    # so a pair in the middle still splits the sentence and is refused.
    t = translate("a + b a=2 banana b=3")
    assert not t.runnable
    t = translate("a + b a=2 a=3")
    assert not t.runnable and "two values" in t.error


def test_an_unknown_word_is_named_in_the_error():
    # "form" for "from" hid the range, and the old error only listed pieces of
    # math (E-78). A word with no fix is still named; "form" itself is fixed
    # to "from" since 6c, with a question first.
    t = translate("integrate x squared for x farm 0 to 2")
    assert not t.runnable and "'farm'" in t.error and "more than one place" in t.error
    t = translate("integrate x squared for x form 0 to 2")
    assert t.needs_confirm and "read 'form' as 'from'" in t.reasons


def test_a_refused_operation_says_what_was_missing():
    # The classifier refuses an integral with no limits (that's an
    # antiderivative). The refusal stands, but the message says to add limits.
    from mathaccel.agent.intent import IntentScore

    class Refuses:
        def classify(self, text):
            return IntentScore("out_of_scope", 0.95, 0.9, {"out_of_scope": 0.95}, source="classifier")

    t = translate("integral of x^2", Refuses())
    assert t.refused and t.request is None and "limits" in t.hint
    assert "a point" in translate("gradient of x^2 y", Refuses()).hint
    # A request for a solution gets the plain refusal, never a hint.
    assert translate("solve the integral of x^2 from 0 to 1", Refuses()).hint is None
    assert translate("solve problem 3", Refuses()).hint is None


@pytest.mark.parametrize("intent", sorted(MISSING))
def test_every_hint_example_runs(intent):
    # The example in each hint must work when typed, or the hint sends you to
    # another error (E-80: the flux example had no word "surface").
    example = re.search(r"like '(.+)'", MISSING[intent]).group(1)
    t = translate(example)
    assert t.request is not None and t.request.intent == intent, t.error


def test_flux_surface_word_is_optional_after_through():
    want = "surface_flux((x, y, z), surface=(u, v, 0), u=0:1, v=0:1)"
    for text in ("flux of (x, y, z) through (u, v, 0) for u from 0 to 1 and v from 0 to 1",
                 "flux of (x, y, z) through the surface (u, v, 0) for u from 0 to 1 and v from 0 to 1",
                 "flux of (x, y, z) across (u, v, 0) for u from 0 to 1 and v from 0 to 1"):
        assert translate(text).request.explicit() == want, text


def test_an_equals_with_nothing_after_it_is_a_question():
    # "what's f equal to" asks for f; "f equals 4" is an equation, which
    # isn't something I compute.
    t = translate("what's x squared equal to at x = 3")
    assert t.request.explicit() == "map_eval(x**2, [x], at=(3))"
    t = translate("x squared equals 4 at x = 2")
    assert not t.runnable and "equation" in t.error


def test_a_slot_value_ends_at_an_english_word():
    t = translate("integrate x^2 for x from 0 to 1 please")
    assert t.request.explicit() == "integrate_nd(x**2, [x=0:1])"
    t = translate("integrate sin x for x from 0 to 2 pi please")
    assert t.request.explicit() == "integrate_nd(sin(x), [x=0:2*pi])"


def test_no_new_numbers_catches_an_invented_number():
    # The check is what would catch a later step (or model) making up a
    # number; here I hand it one directly.
    assert new_numbers([sp.Integer(5), sp.Integer(9)], ["5 / 9"]) == []
    assert new_numbers([sp.Integer(5), sp.Integer(7)], ["5 / 9"]) == ["7"]
    assert new_numbers([sp.Integer(-1), sp.Rational(1, 2)], ["sqrt 2 - x"]) == []


def test_keyword_intent_ties_ask_first():
    score = KeywordIntent().classify("the gradient and the curl of (x, y, z)")
    assert score.margin == 0.0


# ---- running on the simulated board ------------------------------------------------

@pytest.mark.parametrize("typed, op, a, b", [
    ("five divided by nine", FpuOp.DIV, 5.0, 9.0),
    ("square root of 2", FpuOp.SQRT, 2.0, None),
    ("1 divided by 0", FpuOp.DIV, 1.0, 0.0),
    ("atan2 of 1 and 2", FpuOp.ATAN2, 1.0, 2.0),
])
def test_single_ops_match_the_model_bit_for_bit(dev, typed, op, a, b):
    outcome = execute(dev, translate(typed).request)
    a_bits, b_bits = f32_bits(a), f32_bits(b) if b is not None else 0
    assert (outcome.result.bits, outcome.result.flags) == fpu_evaluate(op, a_bits, b_bits)
    assert len(outcome.steps) == 1


def test_constant_chain_runs_every_op_on_the_board(dev):
    outcome = execute(dev, translate("2 plus 3 times 4").request)
    assert [str(s.step) for s in outcome.steps] == ["MUL(3, 4)", "ADD(2, t1)"]
    assert outcome.result.value == 14.0


def test_flags_from_an_earlier_step_are_kept(dev):
    # 1e30 * 1e30 overflows to inf with OF, and min(inf, 3) = 3 looks clean.
    # aux still carries the OF, so the answer isn't reported as clean.
    outcome = execute(dev, translate("min(1e30 * 1e30, 3)").request)
    assert outcome.result.value == 3.0
    assert not outcome.result.clean


@pytest.mark.parametrize("typed, expected", [
    ("integrate x times y for x from 0 to 1 and y from 0 to 2", 1.0),
    ("line integral of (-y, x) along (cos t, sin t) for t from 0 to 2 pi", 2 * math.pi),
    ("flux of (x, y, z) through the surface (sin u cos v, sin u sin v, cos u) for u from 0 to pi and v from 0 to "
     "2 pi", 4 * math.pi),
])
def test_calc_tools_through_chat_give_known_answers(dev, typed, expected):
    result = execute(dev, translate(typed).request).result
    assert result.clean
    assert float(result) == pytest.approx(expected, rel=1e-6)


def test_fields_and_roots(dev):
    grad = execute(dev, translate("gradient of x squared y at (1, 2)").request).result
    assert list(grad.values[0]) == [4.0, 1.0]
    root = execute(dev, translate("root of cos x - x between 0 and 1").request).result
    assert root.converged and float(root) == pytest.approx(0.7390851332, rel=1e-6)


# ---- the chat loop ----------------------------------------------------------------

def _chat(lines: list[str]) -> list[str]:
    """Run the loop on sim with scripted input and return everything it printed."""
    feed = iter(lines)
    printed: list[str] = []

    def type_line(prompt: str) -> str:
        # Running out of lines is Ctrl-D, which input() reports as EOFError.
        try:
            return next(feed)
        except StopIteration:
            raise EOFError from None

    repl.run("sim", input_fn=type_line, out=printed.append)
    return printed


def test_chat_prints_the_operation_before_the_result():
    out = _chat(["five divided by nine", ":quit"])
    op = out.index("  DIV(5, 9)")
    assert out[op + 1].startswith("  = 0.555555582 (0x3F0E38E4)")


def test_chat_waits_and_n_means_not_run():
    out = _chat(["sqrt 2 * 3", "n", ":quit"])
    assert any(line.startswith("  check: no parentheses") for line in out)
    assert "  not run" in out
    assert not any(line.startswith("  =") for line in out)


def test_chat_refuses_and_explains():
    out = _chat(["solve problem 4 for me", "what is 20 dB", ":why", ":quit"])
    assert out[1] == repl.REFUSAL
    assert out[2].startswith("can't read that: dB is ambiguous")
    assert "typed:      what is 20 dB" in out[3]


def test_chat_keeps_going_when_the_board_stops_answering(monkeypatch):
    # E-82: a board that stopped answering ended chat with a traceback. Now
    # chat says what to check and the next request still runs.
    from mathaccel.driver.device import DeviceTimeout

    calls = {"n": 0}
    real = repl.execute

    def silent_once(dev, req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise DeviceTimeout("no response to op 0x01 after 4 attempt(s)")
        return real(dev, req)

    monkeypatch.setattr(repl, "execute", silent_once)
    out = _chat(["five divided by nine", "five divided by nine", ":quit"])
    assert any("the board didn't answer" in line and ":port sim" in line for line in out)
    assert any(line.startswith("  = 0.555555582") for line in out)


def test_flux_integral_is_one_name():
    # E-81: "the flux integral of" left "integral" over as an unknown word.
    t = translate("the flux integral of (x, y, z) through (u, v, 0) for u from 0 to 1 and v from 0 to 1")
    assert t.request.explicit() == "surface_flux((x, y, z), surface=(u, v, 0), u=0:1, v=0:1)"
    assert not any("integral" in r for r in t.reasons)


def test_chat_ends_on_end_of_input():
    # No :quit at all: running out of lines (Ctrl-D) has to close cleanly.
    out = _chat(["5 plus 4"])
    assert any(line.startswith("  = 9") for line in out)


# ---- the CLI still reads its options the same way ------------------------------------

def test_cli_parsers_moved_without_changing_behaviour():
    assert cli.calc_limit("x=0:2*pi") == (sp.Symbol("x"), 0, 2 * sp.pi)
    with pytest.raises(SystemExit, match="a limit looks like x=0:1"):
        cli.calc_limit("x 0 1")

    class Args:
        at = ["1,2"]
        grid = None
        coords = None

    with pytest.raises(SystemExit, match="each --at point needs 3 values"):
        cli.calc_where(Args, 3)
    assert [str(c) for c in cli.calc_coords(sp.sympify("x**2*z"), Args)] == ["x", "y", "z"]


# ---- milestone 6b: e to a number, limits without a variable, short forms ------------

@pytest.mark.parametrize("text, want", [
    ("e to the power of .5", "EXP(0.5)"),
    ("e^0.5", "EXP(0.5)"),
    ("e raised to 1.5", "EXP(1.5)"),
    # Whole and half powers still choose their ops, as before.
    ("e squared", "MUL(e, e)"),
])
def test_e_to_a_number_is_exp(text, want):
    # E-85: these used to become exp(0.5 * ln(e)), with two extra roundings.
    assert translate(text).request.explicit() == want


@pytest.mark.parametrize("text, want", [
    ("integrate x squared from 0 to 2", "integrate_nd(x**2, [x=0:2])"),
    ("integrate 1/(1+x^2) between 0 and 1", "integrate_nd(1/(x**2 + 1), [x=0:1])"),
    ("integrate sin(x) on [0, pi]", "integrate_nd(sin(x), [x=0:pi])"),
    ("integrate x*y for x in [0,1] and y in [0,2]", "integrate_nd(x*y, [x=0:1, y=0:2])"),
    ("integrate x*y for x=0..1, y=0..2", "integrate_nd(x*y, [x=0:1, y=0:2])"),
    ("integrate x*y on 0<=x<=1, 0<=y<=2", "integrate_nd(x*y, [x=0:1, y=0:2])"),
    ("integrate x*y*z for x, y, z all from 0 to 1", "integrate_nd(x*y*z, [x=0:1, y=0:1, z=0:1])"),
    ("integrate exp(-x^2) from -3 through 3", "integrate_nd(exp(-x**2), [x=-3:3])"),
    ("flux of (0,0,1) through (u,v,0) for u,v in [0,1]", "surface_flux((0, 0, 1), surface=(u, v, 0), u=0:1, v=0:1)"),
    ("line integral of x*y along (t, t^2) t=0..1", "line_integral(x*y, curve=(t, t**2), t=0:1)"),
    # The old forms still read the same way.
    ("integrate x*y for y from 0 to x and x from 0 to 1", "integrate_nd(x*y, [y=0:x, x=0:1])"),
])
def test_more_ways_to_write_limits(text, want):
    t = translate(text)
    assert t.runnable and t.request.explicit() == want, t.error


def test_a_bare_range_asks_and_two_variables_need_names():
    # "0 to 1" at the end could be part of "e to the ...", so it asks first.
    t = translate("integrate e to the minus x squared 0 to 1")
    assert t.request.explicit() == "integrate_nd(exp(-x**2), [x=0:1])" and t.needs_confirm
    assert any("as the limits of x" in r for r in t.reasons)
    # With two variables and a range with no name, I won't pick one.
    assert not translate("integrate x*y between 0 and 1").runnable


@pytest.mark.parametrize("text", [
    "int arcsech of 1+x^2 between 0 and 1",        # an unknown operation in front of the formula
    "integrate x cubd from 0 to 1",                 # a typo with two fixes (cube, cubed), right after the math
    "integrate x2 from 0 to 1",                     # a number stuck to a variable
])
def test_unknown_words_next_to_the_math_stop_the_read(text):
    # Leaving any of these out would change the formula, so nothing is proposed.
    assert not translate(text).runnable


def test_an_equation_keeps_its_right_side_next_to_a_bracket():
    # "x in [0,1]" once took the x that was the right side of "cos x = x".
    t = translate("find root of cos x = x in [0,1]")
    assert t.request.explicit() == "root_find(-x + cos(x), x, bracket=x=0:1, method=bisect)"


def test_every_short_form_entry_rewrites_its_own_example():
    from mathaccel.agent import lexicon
    for pattern, _, example in lexicon.ENTRIES:
        assert re.search(pattern, example), (pattern, example)
        _, changes = lexicon.expand(example)
        assert changes, example


@pytest.mark.parametrize("text, want", [
    ("int exp(-x^2) from -3 thru 3", "integrate_nd(exp(-x**2), [x=-3:3])"),
    ("calculate integral of 1 divided by (1+x squared) frm zero to one", "integrate_nd(1/(x**2 + 1), [x=0:1])"),
    ("find area under 1/(1+x^2) for x going from 0 to 1", "integrate_nd(1/(x**2 + 1), [x=0:1])"),
    ("log base e of 10", "LN(10)"),
    ("ln10", "LN(10)"),
    ("compute eulers number to the power of 0.5", "EXP(0.5)"),
    ("deriv of x cubed evaluated at x=2", "grad(x**3, [x], at=(2))"),
    ("slope of x^3 at x = 2", "grad(x**3, [x], at=(2))"),
    ("compute nabla dot (x,y,z) at x=1, y=2, z=3", "div((x, y, z), [x, y, z], at=(1, 2, 3))"),
    ("nabla cross (-y, x, 0) evaluated at (1, 2, 0)", "curl_at((-y, x, 0), [x, y, z], at=(1, 2, 0))"),
])
def test_short_forms_reach_the_right_operation(text, want):
    t = translate(text)
    assert t.runnable and t.request.explicit() == want, t.error
    # Each change is recorded, so :why can show it.
    assert t.normalized.conversions


# ---- milestone 6c: spelling that asks first, and what must never be dropped ---------

@pytest.mark.parametrize("text, want, fix", [
    ("integrate e to the minux x squared for x from 0 to 1", "integrate_nd(exp(-x**2), [x=0:1])", ("minux", "minus")),
    ("integrate x squared for x form 0 to 2", "integrate_nd(x**2, [x=0:2])", ("form", "from")),
    ("whats x sqaured sin y at (1,2)", "map_eval(x**2*sin(y), [x, y], at=(1, 2))", ("sqaured", "squared")),
    ("5 divded by 9", "DIV(5, 9)", ("divded", "divided")),
    ("the gradent of x*y at (1,2)", "grad(x*y, [x, y], at=(1, 2))", ("gradent", "gradient")),
])
def test_a_spelling_fix_always_asks_first(text, want, fix):
    t = translate(text)
    assert t.request.explicit() == want and t.needs_confirm
    assert f"read {fix[0]!r} as {fix[1]!r}" in t.reasons


@pytest.mark.parametrize("word", ["cot", "sine", "grad", "plug", "cross", "step", "nabla", "fiev", "thrity"])
def test_words_spelling_leaves_alone(word):
    # Function names, words the reader or the short-form table knows, and
    # anything that would become a number word.
    from mathaccel.agent.normalize import normalize
    assert not normalize(f"{word} of 2").corrections


def test_two_candidates_means_no_fix():
    from mathaccel.agent import spelling
    # "cubes" is one edit from both "cube" and "cubed", so it's left as typed.
    # A word under 4 letters is never touched at all.
    assert spelling.correct("roo")[1] == []
    near = [v for v in spelling.VOCABULARY if spelling.edits("cubes", v) == 1]
    assert len(near) == 2 and spelling.correct("cubes")[1] == []


def test_a_letter_with_digits_names_its_readings():
    t = translate("integrate x2 from 0 to 1")
    assert not t.runnable and "x*2, x^2 or a variable named x2" in t.error


@pytest.mark.parametrize("text", ["sin of 30 in the degrees", "integrate x at 5 points"])
def test_a_unit_or_count_word_is_never_dropped(text):
    # Leaving "degrees" out runs SIN(30) in radians; leaving "points" out reads "at 5" as x = 5.
    assert not translate(text).runnable


@pytest.mark.parametrize("text, want", [
    ("sin x + 1 at x = 0.5", "map_eval(sin(x) + 1, [x], at=(0.5))"),
    ("integrate sin x plus 2 from 0 to 1", "integrate_nd(sin(x) + 2, [x=0:1])"),
])
def test_a_bare_call_before_an_operator_reads_the_usual_way_and_asks(text, want):
    # Decided in 6c: sin x + 1 is sin(x) + 1, but the brackets are missing, so ask.
    t = translate(text)
    assert t.request.explicit() == want and t.needs_confirm
    assert any("no parentheses" in r for r in t.reasons)
    # "sin u cos v" has no operator after the bare call, so it doesn't ask for that.
    assert not translate("flux of (x, y, z) through (sin u cos v, sin u sin v, cos u) for u from 0 to pi "
                         "and v from 0 to 2 pi").needs_confirm


@pytest.mark.parametrize("text", [
    "eval e^2x at x = 1",          # e^(2x) or (e^2)*x
    "whats 1/2x when x = 3",       # 1/(2x) or x/2
    "whats cos of one third pi",   # the (1/3) brackets were mine, not typed
    "4.7 kohm times 10 mv ohms",   # a unit word I can't place
])
def test_scored_half_faults_stay_held(text):
    # E-91: set 5a's scored half had these run or proposed wrong. Now none is
    # proposed; each error says what to type instead.
    assert not translate(text).runnable


# ---- milestone 7 ---------------------------------------------------------------------

@pytest.mark.parametrize("text, want", [
    # points
    ("x*y*z at 1,2,3", "map_eval(x*y*z, [x, y, z], at=(1, 2, 3))"),
    ("whats the gradient of x*y*z at 1 2 3", "grad(x*y*z, [x, y, z], at=(1, 2, 3))"),
    ("plug 1 into x and 2 into y for x^2 multiplied by sin(y)", "map_eval(x**2*sin(y), [x, y], at=(1, 2))"),
    ("plug in one half for x in exp(-x)*cos(x)", "map_eval(exp(-x)*cos(x), [x], at=(0.5))"),
    ("calculate e to the minus x times cos(x) for x being 0.5", "map_eval(exp(-x)*cos(x), [x], at=(0.5))"),
    # run-together variables, names and bare vectors
    ("eval xyz at (1, 2, 3)", "map_eval(x*y*z, [x, y, z], at=(1, 2, 3))"),
    ("divergence of field x,y,z at 1,2,3", "div((x, y, z), [x, y, z], at=(1, 2, 3))"),
    ("whats the divergence of F=(x,y,z) at (1,2,3)", "div((x, y, z), [x, y, z], at=(1, 2, 3))"),
    ("evaluate del dot the vector x comma y comma z where x=1 y=2 z=3", "div((x, y, z), [x, y, z], at=(1, 2, 3))"),
    ("curl of (yz, xz, xy) at (1,1,1)", "curl_at((y*z, x*z, x*y), [x, y, z], at=(1, 1, 1))"),
    # operations in words
    ("divide 5 by nine", "DIV(5, 9)"),
    ("subtract 2.5 from 7", "SUB(7, 2.5)"),
    ("add 2 to the product of 3 and 4", "t1 = MUL(3, 4); t2 = ADD(2, t1)"),
    ("ratio of 5 to 9 plz", "DIV(5, 9)"),
    ("integrate one over the quantity one plus x squared from 0 to 1", "integrate_nd(1/(x**2 + 1), [x=0:1])"),
    ("whats 2 to the 1/2 power", "SQRT(2)"),
    # ranges, grids, curves, surfaces, roots, units
    ("int_0^2 x^2 dx pls", "integrate_nd(x**2, [x=0:2])"),
    ("area under sin(x) from x=0 to x=pi", "integrate_nd(sin(x), [x=0:pi])"),
    ("x^2 at 5 evenly spaced pts from 0 to 1", "map_eval(x**2, [x], grid=[x=0:1:5])"),
    ("evaluate x squared on a 5 point uniform grid over [0,1]", "map_eval(x**2, [x], grid=[x=0:1:5])"),
    ("integrate xy ds along parabola r(t) = (t, t^2) for t in [0,1]", "line_integral(x*y, curve=(t, t**2), t=0:1)"),
    ("flux of F=(x,y,z) thru sphere r(u,v)=(sin u cos v, sin u sin v, cos u), u in [0,pi], v in [0,2pi]",
     "surface_flux((x, y, z), surface=(sin(u)*cos(v), sin(u)*sin(v), cos(u)), u=0:pi, v=0:2*pi)"),
    ("root of x^2 - 2 = 0 on the interval [1, 2]", "root_find(x**2 - 2, x, bracket=x=1:2, method=bisect)"),
    ("sin of 30 in degrees", "t1 = MUL(30, pi); t2 = DIV(t1, 180); t3 = SIN(t2)"),
    ("atan2 for the point x 2 y 1", "ATAN2(1, 2)"),
])
def test_milestone_7_wordings(text, want):
    t = translate(text)
    assert t.runnable and t.request.explicit() == want, t.error


@pytest.mark.parametrize("text, reason", [
    ("difference between seven and two point five", "difference between"),
    ("4.7 kohm times 10 ma", "mA"),
    ("double integral of x^2+y^2 over [-1,1]x[-1,1]", "order x, y"),
    ("double integrate x squared plus y squared both variables from -1 to 1", "each of x, y"),
])
def test_milestone_7_readings_that_ask_first(text, reason):
    t = translate(text)
    assert t.runnable and t.needs_confirm and any(reason in r for r in t.reasons), (t.error, t.reasons)


@pytest.mark.parametrize("text", [
    "cosine of pi over 3",                            # cos(pi)/3 or cos(pi/3) (E-93)
    "dbl int x squared plus y squared x and y range -1 to 1 for z",  # a limit for a variable not in the formula
    "derivative of sin(x) at x = 0.5",                # names grad while the classifier may say evaluate (E-92)
    "integrate x times y from 0 to 1",                # two variables, one unnamed range
])
def test_milestone_7_holds(text):
    t = translate(text)
    assert not (t.runnable and t.request.explicit().startswith(("map_eval(sin", "t1 = COS(pi)"))), t.error
    if text.startswith(("cosine", "integrate x times")):
        assert not t.runnable


def test_and_is_not_three_variables():
    # E-94: "x and y range -1 to 1" once gave limits for a, n and d too.
    t = translate("dbl int x squared plus y squared x and y range -1 to 1")
    assert t.request.explicit() == "integrate_nd(x**2 + y**2, [x=-1:1, y=-1:1])"
