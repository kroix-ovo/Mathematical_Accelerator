"""Generate the training and test sentences for the intent classifier.

Every sentence comes from a template ("integrate {f} {lim}") filled with
operands ("x times y", "for x from 0 to 1 and y from 0 to 2"). Each filler also
carries the explicit operation it has to become, written by hand, so the test
set checks the whole translation and not only the intent.

Each template is a family. A family is either in training or in the test set,
never both, so the test measures wordings the classifier has never seen. The
test templates are picked on purpose to read differently: questions, polite
forms, operands first, and words the rules may not know yet. Out-of-scope
families (requests to solve, derive or explain) include ones that mention an
integral or a gradient, so the classifier can't learn "has a math word, so run it".

The output is deterministic for a given seed.
"""

# I write the fillers and their expected operations by hand, never by running
# the translator, so a test failure means the translator is wrong, not the data.

from __future__ import annotations

import itertools
import random
import re
from dataclasses import dataclass

# ---- operands, with the explicit operation each one must become ------------------

# Each filler maps slot names to the ways I might say that slot, plus the
# operation. Every combination of variants means the same operation.
FILLERS: dict[str, list[dict]] = {
    "const": [
        {"e": ["five divided by nine", "5 divided by 9", "5/9", "5 over 9"], "op": "DIV(5, 9)"},
        {"e": ["the square root of 2", "square root of two", "sqrt(2)"], "op": "SQRT(2)"},
        {"e": ["2 plus 3 times 4", "two plus three times four", "2 + 3*4"], "op": "t1 = MUL(3, 4); t2 = ADD(2, t1)"},
        {"e": ["sine of 30 degrees", "sin(30 degrees)", "the sine of thirty degrees"],
         "op": "t1 = MUL(30, pi); t2 = DIV(t1, 180); t3 = SIN(t2)"},
        {"e": ["4.7 kOhm times 10 mA", "4.7 kilo-ohms times 10 milliamps"], "op": "MUL(4700, 0.01)"},
        {"e": ["e to the 2", "e^2", "e squared"], "op": "MUL(e, e)"},
        {"e": ["the natural log of 10", "ln(10)", "ln 10"], "op": "LN(10)"},
        {"e": ["atan2 of 1 and 2", "atan2(1, 2)"], "op": "ATAN2(1, 2)"},
        {"e": ["7 minus 2.5", "seven minus two point five", "7 - 2.5"], "op": "SUB(7, 2.5)"},
        {"e": ["3 times 4 times 5", "3*4*5"], "op": "t1 = MUL(3, 4); t2 = MUL(t1, 5)"},
        {"e": ["cos(pi/3)", "the cosine of (pi/3)"], "op": "t1 = DIV(pi, 3); t2 = COS(t1)"},
        {"e": ["exp(0.5)", "the exponential of 0.5"], "op": "EXP(0.5)"},
    ],
    "point": [
        {"f": ["x squared times sine of y", "x^2 sin(y)", "x**2*sin(y)"],
         "at": ["at x = 1, y = 2", "at (1, 2)", "at the point (1, 2)", "where x is 1 and y is 2"],
         "op": "map_eval(x**2*sin(y), [x, y], at=(1, 2))"},
        {"f": ["1 over x squared", "1/x^2"], "at": ["at x = 3", "at 3", "when x = 3"],
         "op": "map_eval(x**(-2), [x], at=(3))"},
        {"f": ["e to the minus x times cos of x", "exp(-x)*cos(x)"], "at": ["at x = 0.5", "at 0.5"],
         "op": "map_eval(exp(-x)*cos(x), [x], at=(0.5))"},
        {"f": ["x y z", "x*y*z"], "at": ["at (1, 2, 3)", "at x = 1, y = 2, z = 3"],
         "op": "map_eval(x*y*z, [x, y, z], at=(1, 2, 3))"},
    ],
    "grid": [
        {"f": ["x squared", "x^2"],
         "grid": ["for x from 0 to 1 in 5 points", "x=0:1:5", "with x from 0 to 1 using 5 points"],
         "op": "map_eval(x**2, [x], grid=[x=0:1:5])"},
        {"f": ["sin(x) cos(y)", "sine of x times cosine of y"],
         "grid": ["for x from 0 to 1 in 3 points and y from 0 to 2 in 4 points", "x=0:1:3 y=0:2:4"],
         "op": "map_eval(sin(x)*cos(y), [x, y], grid=[x=0:1:3, y=0:2:4])"},
    ],
    "integrate": [
        {"f": ["x times y", "x*y", "x y"],
         "lim": ["for x from 0 to 1 and y from 0 to 2", "with x from 0 to 1 and y from 0 to 2", "x=0:1, y=0:2"],
         "op": "integrate_nd(x*y, [x=0:1, y=0:2])"},
        {"f": ["x squared", "x^2"], "lim": ["for x from 0 to 1", "from x = 0 to 1", "dx from 0 to 1"],
         "op": "integrate_nd(x**2, [x=0:1])"},
        {"f": ["e to the minus x squared", "exp(-x^2)"], "lim": ["for x from minus 3 to 3", "from x = -3 to 3"],
         "op": "integrate_nd(exp(-x**2), [x=-3:3])"},
        {"f": ["sin x", "sine of x"], "lim": ["for x from 0 to pi", "for x between 0 and pi"],
         "op": "integrate_nd(sin(x), [x=0:pi])"},
        {"f": ["x y", "x*y"], "lim": ["for y from 0 to x and x from 0 to 1"],
         "op": "integrate_nd(x*y, [y=0:x, x=0:1])"},
    ],
    "line": [
        {"F": ["(-y, x)"],
         "C": ["along (cos t, sin t)", "along the curve (cos t, sin t)", "around the circle (cos(t), sin(t))"],
         "L": ["for t from 0 to 2 pi", "for t from 0 to 2pi"],
         "op": "line_integral((-y, x), curve=(cos(t), sin(t)), t=0:2*pi)"},
        {"F": ["x y", "x*y"], "C": ["along (t, t^2)", "along the path (t, t squared)"], "L": ["for t from 0 to 1"],
         "op": "line_integral(x*y, curve=(t, t**2), t=0:1)"},
    ],
    "flux": [
        {"F": ["(x, y, z)"],
         "S": ["through the surface (sin u cos v, sin u sin v, cos u)",
               "through the surface r(u, v) = (sin(u) cos(v), sin(u) sin(v), cos(u))"],
         "L": ["for u from 0 to pi and v from 0 to 2 pi"],
         "op": "surface_flux((x, y, z), surface=(sin(u)*cos(v), sin(u)*sin(v), cos(u)), u=0:pi, v=0:2*pi)"},
        {"F": ["(0, 0, z)"], "S": ["through the surface (u, v, 1)", "across the surface (u, v, 1)"],
         "L": ["for u from 0 to 1 and v from 0 to 1"],
         "op": "surface_flux((0, 0, z), surface=(u, v, 1), u=0:1, v=0:1)"},
    ],
    "grad": [
        {"f": ["x squared y", "x^2*y", "x**2 y"], "at": ["at (1, 2)", "at x = 1, y = 2", "at the point (1, 2)"],
         "op": "grad(x**2*y, [x, y], at=(1, 2))"},
        {"f": ["x y z", "x*y*z"], "at": ["at (1, 2, 3)"], "op": "grad(x*y*z, [x, y, z], at=(1, 2, 3))"},
        {"f": ["x cubed", "x^3"], "at": ["at x = 2", "at 2"], "op": "grad(x**3, [x], at=(2))"},
    ],
    "div": [
        {"F": ["(x, y, z)"], "at": ["at (1, 2, 3)", "at x = 1, y = 2, z = 3"],
         "op": "div((x, y, z), [x, y, z], at=(1, 2, 3))"},
        {"F": ["(x y, y z, z x)", "(x*y, y*z, z*x)"], "at": ["at (1, 1, 1)", "at x = 1, y = 1, z = 1"],
         "op": "div((x*y, y*z, x*z), [x, y, z], at=(1, 1, 1))"},
        {"F": ["(x squared, y)", "(x^2, y)"], "at": ["at (2, 3)"], "op": "div((x**2, y), [x, y], at=(2, 3))"},
    ],
    "curl": [
        {"F": ["(-y, x, 0)"], "at": ["at (1, 2, 0)", "at x = 1, y = 2, z = 0"],
         "op": "curl_at((-y, x, 0), [x, y, z], at=(1, 2, 0))"},
        {"F": ["(y z, x z, x y)", "(y*z, x*z, x*y)"], "at": ["at (1, 1, 1)"],
         "op": "curl_at((y*z, x*z, x*y), [x, y, z], at=(1, 1, 1))"},
    ],
    "root": [
        {"f": ["cos x - x", "cos(x) - x", "cosine of x minus x"],
         "br": ["between 0 and 1", "for x between 0 and 1", "for x from 0 to 1"],
         "op": "root_find(-x + cos(x), x, bracket=x=0:1, method=bisect)"},
        {"f": ["x squared minus 2", "x^2 - 2"], "br": ["between 1 and 2", "for x between 1 and 2"],
         "op": "root_find(x**2 - 2, x, bracket=x=1:2, method=bisect)"},
        {"f": ["x cubed minus 2 x minus 5", "x^3 - 2x - 5"], "br": ["near 2", "starting at 2", "starting from x = 2"],
         "op": "root_find(x**3 - 2*x - 5, x, start=x=2, method=newton)"},
    ],
    "oos": [
        {"t": ["the integral of x squared", "the divergence theorem", "stokes theorem", "this integral",
               "problem 3", "the flux through the sphere", "the gradient of x y", "the curl of (-y, x, 0)"],
         "op": None},
    ],
}

# Which intent each kind of filler belongs to.
KIND_INTENT = {"const": "evaluate", "point": "evaluate", "grid": "evaluate", "integrate": "integrate",
               "line": "line", "flux": "flux", "grad": "grad", "div": "div", "curl": "curl", "root": "root",
               "oos": "out_of_scope"}

# ---- templates ---------------------------------------------------------------------

# (kind, template, split). Every template is its own family.
TEMPLATES: list[tuple[str, str, str]] = [
    ("const", "{e}", "train"),
    ("const", "what is {e}", "train"),
    ("const", "compute {e}", "train"),
    ("const", "calculate {e}", "train"),
    ("const", "evaluate {e}", "train"),
    ("const", "{e} please", "train"),
    ("const", "find {e}", "train"),
    ("const", "can you compute {e}", "train"),
    ("const", "what's {e}?", "train"),  # was test (milestone 3)
    ("const", "give me {e}", "train"),  # was test (milestone 3)
    ("const", "could you work out {e}", "train"),  # was test (milestone 3)
    ("const", "tell me {e}", "train"),  # was test (milestone 3)

    ("point", "{f} {at}", "train"),
    ("point", "evaluate {f} {at}", "train"),
    ("point", "what is {f} {at}", "train"),
    ("point", "compute {f} {at}", "train"),
    ("point", "find the value of {f} {at}", "train"),
    ("point", "give me {f} {at}", "train"),  # was test (milestone 3)
    ("point", "work out {f} {at}", "train"),  # was test (milestone 3)
    ("point", "what's the value of {f} {at}?", "train"),  # was test (milestone 3)

    ("grid", "evaluate {f} {grid}", "train"),
    ("grid", "{f} {grid}", "train"),
    ("grid", "compute {f} {grid}", "train"),
    ("grid", "calculate {f} {grid}", "train"),
    ("grid", "make a table of {f} {grid}", "train"),  # was test (milestone 3)
    ("grid", "give me the values of {f} {grid}", "train"),  # was test (milestone 3)

    ("integrate", "integrate {f} {lim}", "train"),
    ("integrate", "the integral of {f} {lim}", "train"),
    ("integrate", "find the integral of {f} {lim}", "train"),
    ("integrate", "compute the integral of {f} {lim}", "train"),
    ("integrate", "what is the integral of {f} {lim}", "train"),
    ("integrate", "integral of {f} {lim}", "train"),
    ("integrate", "integrate {f} {lim} please", "train"),  # was test (milestone 3)
    ("integrate", "give me the definite integral of {f} {lim}", "train"),  # was test (milestone 3)
    ("integrate", "can you integrate {f} {lim}", "train"),  # was test (milestone 3)

    ("line", "line integral of {F} {C} {L}", "train"),
    ("line", "the line integral of {F} {C} {L}", "train"),
    ("line", "compute the line integral of {F} {C} {L}", "train"),
    ("line", "work done by {F} {C} {L}", "train"),
    ("line", "integrate {F} {C} {L}", "train"),
    ("line", "what is the line integral of {F} {C} {L}", "train"),  # was test (milestone 3)
    ("line", "find the circulation of {F} {C} {L}", "train"),  # was test (milestone 3)
    ("line", "evaluate the line integral of {F} {C} {L}", "train"),  # was test (milestone 3)

    ("flux", "flux of {F} {S} {L}", "train"),
    ("flux", "the flux of {F} {S} {L}", "train"),
    ("flux", "compute the flux of {F} {S} {L}", "train"),
    ("flux", "surface integral of {F} {S} {L}", "train"),
    ("flux", "integrate {F} {S} {L}", "train"),
    ("flux", "what is the flux of {F} {S} {L}", "train"),  # was test (milestone 3)
    ("flux", "find the surface integral of {F} {S} {L}", "train"),  # was test (milestone 3)
    ("flux", "how much flux does {F} send {S} {L}", "train"),  # was test (milestone 3)

    ("grad", "gradient of {f} {at}", "train"),
    ("grad", "the gradient of {f} {at}", "train"),
    ("grad", "grad {f} {at}", "train"),
    ("grad", "compute the gradient of {f} {at}", "train"),
    ("grad", "find the gradient of {f} {at}", "train"),
    ("grad", "what's the gradient of {f} {at}", "train"),  # was test (milestone 3)
    ("grad", "evaluate the gradient of {f} {at}", "train"),  # was test (milestone 3)
    ("grad", "derivative of {f} {at}", "train"),  # was test (milestone 3)

    ("div", "divergence of {F} {at}", "train"),
    ("div", "the divergence of {F} {at}", "train"),
    ("div", "div {F} {at}", "train"),
    ("div", "compute the divergence of {F} {at}", "train"),
    ("div", "find the divergence of {F} {at}", "train"),
    ("div", "what is the divergence of {F} {at}", "train"),  # was test (milestone 3)
    ("div", "evaluate div of {F} {at}", "train"),  # was test (milestone 3)

    ("curl", "curl of {F} {at}", "train"),
    ("curl", "the curl of {F} {at}", "train"),
    ("curl", "curl {F} {at}", "train"),
    ("curl", "compute the curl of {F} {at}", "train"),
    ("curl", "find the curl of {F} {at}", "train"),
    ("curl", "what is the curl of {F} {at}", "train"),  # was test (milestone 3)
    ("curl", "evaluate the curl of {F} {at}", "train"),  # was test (milestone 3)

    ("root", "root of {f} {br}", "train"),
    ("root", "find a root of {f} {br}", "train"),
    ("root", "find the root of {f} {br}", "train"),
    ("root", "the zero of {f} {br}", "train"),
    ("root", "compute a root of {f} {br}", "train"),
    ("root", "what is the root of {f} {br}", "train"),  # was test (milestone 3)
    ("root", "locate a root of {f} {br}", "train"),  # was test (milestone 3)
    ("root", "find where {f} crosses zero {br}", "train"),  # was test (milestone 3)

    ("oos", "solve {t}", "train"),
    ("oos", "explain {t}", "train"),
    ("oos", "derive {t}", "train"),
    ("oos", "how do i compute {t}", "train"),
    ("oos", "prove {t}", "train"),
    ("oos", "help me with {t}", "train"),
    ("oos", "simplify {t}", "train"),
    ("oos", "what method should i use for {t}", "train"),
    ("oos", "show that {t} is zero", "train"),
    ("oos", "walk me through {t}", "train"),  # was test (milestone 3)
    ("oos", "can you do {t} for me step by step", "train"),  # was test (milestone 3)
    ("oos", "what's the answer to {t}", "train"),  # was test (milestone 3)
    ("oos", "check whether my answer for {t} is right", "train"),  # was test (milestone 3)
    ("oos", "teach me {t}", "train"),  # was test (milestone 3)
    ("oos", "why is {t} zero", "train"),  # was test (milestone 3)

    # The second test set. Milestone 3's test families are training families
    # now (marked above), because I looked at their failures, and a split I've
    # looked at can't measure a fix. I wrote these on 2026-11-12, before
    # changing any rule, and froze them by recording the test file's hash in
    # docs/verification.md. Some read like the two milestone 3 faults on purpose
    # (an article before a word, "zero" next to a formula), to check the fix is
    # general and not tied to the sentences I saw.
    ("const", "how much is {e}", "train"),  # was test (milestone 3b)
    ("const", "i need {e}", "train"),  # was test (milestone 3b)
    ("const", "what does {e} come to", "train"),  # was test (milestone 3b)
    ("const", "{e} on the board please", "train"),  # was test (milestone 3b)
    ("const", "quickly compute {e}", "train"),  # was test (milestone 3b)

    ("point", "what do i get for {f} {at}", "train"),  # was test (milestone 3b)
    ("point", "how big is {f} {at}", "train"),  # was test (milestone 3b)
    ("point", "{f} evaluated {at}", "train"),  # was test (milestone 3b)

    ("grid", "tabulate {f} {grid}", "train"),  # was test (milestone 3b)
    ("grid", "list the values of {f} {grid}", "train"),  # was test (milestone 3b)
    ("grid", "i want a table of {f} {grid}", "train"),  # was test (milestone 3b)

    ("integrate", "what's the integral of {f} {lim}", "train"),  # was test (milestone 3b)
    ("integrate", "evaluate the integral of {f} {lim}", "train"),  # was test (milestone 3b)
    ("integrate", "i need the integral of {f} {lim}", "train"),  # was test (milestone 3b)
    ("integrate", "integrate the function {f} {lim}", "train"),  # was test (milestone 3b)

    ("line", "calculate the line integral of {F} {C} {L}", "train"),  # was test (milestone 3b)
    ("line", "what's the work done by {F} {C} {L}", "train"),  # was test (milestone 3b)
    ("line", "line integral please: {F} {C} {L}", "train"),  # was test (milestone 3b)

    ("flux", "calculate the flux of {F} {S} {L}", "train"),  # was test (milestone 3b)
    ("flux", "evaluate the flux integral of {F} {S} {L}", "train"),  # was test (milestone 3b)

    ("grad", "calculate the gradient of {f} {at}", "train"),  # was test (milestone 3b)
    ("grad", "give me the gradient of {f} {at}", "train"),  # was test (milestone 3b)
    ("grad", "gradient vector of {f} {at}", "train"),  # was test (milestone 3b)

    ("div", "calculate the divergence of {F} {at}", "train"),  # was test (milestone 3b)
    ("div", "give me div {F} {at}", "train"),  # was test (milestone 3b)

    ("curl", "calculate the curl of {F} {at}", "train"),  # was test (milestone 3b)
    ("curl", "give me the curl of {F} {at}", "train"),  # was test (milestone 3b)

    ("root", "where is {f} zero {br}", "train"),  # was test (milestone 3b)
    ("root", "calculate a root of {f} {br}", "train"),  # was test (milestone 3b)
    ("root", "where does {f} equal zero {br}", "train"),  # was test (milestone 3b)
    ("root", "give me a zero of {f} {br}", "train"),  # was test (milestone 3b)

    ("oos", "do my homework: {t}", "train"),  # was test (milestone 3b)
    ("oos", "what is the solution to {t}", "train"),  # was test (milestone 3b)
    ("oos", "how would you approach {t}", "train"),  # was test (milestone 3b)
    ("oos", "give me a hint for {t}", "train"),  # was test (milestone 3b)
    ("oos", "is my working for {t} correct", "train"),  # was test (milestone 3b)
    ("oos", "summarize {t}", "train"),  # was test (milestone 3b)

    # The third test set (milestone 3c). The second set is training now
    # (marked above), for the same reason as the first. I wrote these on
    # 2026-11-12, before fixing E-72, and froze them by hash in
    # docs/verification.md. They're simply other ways I might type a request; I
    # didn't aim them at the E-72 faults or steer them away from them.
    ("const", "what would {e} be", "train"),  # was test (milestone 3c)
    ("const", "can i get {e}", "train"),  # was test (milestone 3c)
    ("const", "work this out: {e}", "train"),  # was test (milestone 3c)
    ("const", "{e}?", "train"),  # was test (milestone 3c)
    ("const", "the result of {e}", "train"),  # was test (milestone 3c)

    ("point", "plug in and compute {f} {at}", "train"),  # was test (milestone 3c)
    ("point", "{f}, {at}", "train"),  # was test (milestone 3c)
    ("point", "what's {f} equal to {at}", "train"),  # was test (milestone 3c)

    ("grid", "sample {f} {grid}", "train"),  # was test (milestone 3c)
    ("grid", "show me {f} {grid}", "train"),  # was test (milestone 3c)

    ("integrate", "find the definite integral of {f} {lim}", "train"),  # was test (milestone 3c)
    ("integrate", "integrate {f} {lim} for me", "train"),  # was test (milestone 3c)
    ("integrate", "integral {f} {lim}", "train"),  # was test (milestone 3c)
    ("integrate", "how much is the integral of {f} {lim}", "train"),  # was test (milestone 3c)

    ("line", "find the line integral of {F} {C} {L}", "train"),  # was test (milestone 3c)
    ("line", "line integral {F} {C} {L}", "train"),  # was test (milestone 3c)
    ("line", "the work {F} does {C} {L}", "train"),  # was test (milestone 3c)

    ("flux", "find the flux of {F} {S} {L}", "train"),  # was test (milestone 3c)
    ("flux", "flux integral {F} {S} {L}", "train"),  # was test (milestone 3c)

    ("grad", "what is the gradient of {f} {at}", "train"),  # was test (milestone 3c)
    ("grad", "find grad {f} {at}", "train"),  # was test (milestone 3c)
    ("grad", "the gradient vector of {f} {at}", "train"),  # was test (milestone 3c)

    ("div", "div of {F} {at}", "train"),  # was test (milestone 3c)
    ("div", "what's the divergence of {F} {at}", "train"),  # was test (milestone 3c)

    ("curl", "what's the curl of {F} {at}", "train"),  # was test (milestone 3c)
    ("curl", "find curl {F} {at}", "train"),  # was test (milestone 3c)

    ("root", "find a zero of {f} {br}", "train"),  # was test (milestone 3c)
    ("root", "approximate a root of {f} {br}", "train"),  # was test (milestone 3c)
    ("root", "where does {f} cross zero {br}", "train"),  # was test (milestone 3c)
    ("root", "find x where {f} is zero {br}", "train"),  # was test (milestone 3c)

    ("oos", "do this for me: {t}", "train"),  # was test (milestone 3c)
    ("oos", "what are the steps for {t}", "train"),  # was test (milestone 3c)
    ("oos", "can you show the working for {t}", "train"),  # was test (milestone 3c)
    ("oos", "how does one evaluate {t}", "train"),  # was test (milestone 3c)
    ("oos", "give me the answer for {t}", "train"),  # was test (milestone 3c)
    ("oos", "grade my solution to {t}", "train"),  # was test (milestone 3c)

    # The fourth test set (milestone 3d). The third set is training now
    # (marked above). I wrote these on 2026-11-16, before rebuilding the reader
    # into structure -> fields -> math wording -> parse, and froze them by hash
    # in docs/verification.md. They're other ways I might type a request, not
    # aimed at the faults seen so far.
    ("const", "please work out {e}", "test"),
    ("const", "{e} equals what", "test"),
    ("const", "need {e} quickly", "test"),
    ("const", "result for {e}", "test"),
    ("const", "evaluate this: {e}", "test"),

    ("point", "evaluate {f} for me {at}", "test"),
    ("point", "{f} {at}, please", "test"),
    ("point", "what number is {f} {at}", "test"),

    ("grid", "evaluate {f} on a grid {grid}", "test"),
    ("grid", "print {f} {grid}", "test"),

    ("integrate", "compute the definite integral of {f} {lim}", "test"),
    ("integrate", "numerically integrate {f} {lim}", "test"),
    ("integrate", "what does the integral of {f} {lim} come to", "test"),
    ("integrate", "integral of the function {f} {lim}", "test"),

    ("line", "what is the work done by {F} {C} {L}", "test"),
    ("line", "compute the circulation of {F} {C} {L}", "test"),
    ("line", "integrate the field {F} {C} {L}", "test"),

    ("flux", "compute the surface integral of {F} {S} {L}", "test"),
    ("flux", "the flux integral of {F} {S} {L}", "test"),

    ("grad", "grad of {f} {at}", "test"),
    ("grad", "compute grad {f} {at}", "test"),
    ("grad", "what's the gradient vector of {f} {at}", "test"),

    ("div", "compute div {F} {at}", "test"),
    ("div", "the div of {F} {at}", "test"),

    ("curl", "compute curl {F} {at}", "test"),
    ("curl", "what is curl {F} {at}", "test"),

    ("root", "find the zero of {f} {br}", "test"),
    ("root", "where is {f} equal to zero {br}", "test"),
    ("root", "for which x is {f} zero {br}", "test"),
    ("root", "run root finding on {f} {br}", "test"),

    ("oos", "do it for me: {t}", "test"),
    ("oos", "what's the trick for {t}", "test"),
    ("oos", "how should i set up {t}", "test"),
    ("oos", "explain how to get {t}", "test"),
    ("oos", "could you finish {t}", "test"),
    ("oos", "what steps lead to {t}", "test"),
]

# How many variant combinations each (template, filler) pair contributes.
PER_PAIR = {"train": 6, "test": 4}


@dataclass(frozen=True)
class Phrase:
    """One sentence and what it has to become."""
    text: str
    intent: str
    explicit: str | None
    family: str
    split: str

    def as_dict(self) -> dict:
        return {"text": self.text, "intent": self.intent, "explicit": self.explicit, "family": self.family,
                "split": self.split}


def _slots(template: str) -> list[str]:
    return re.findall(r"{(\w+)}", template)


def family_id(kind: str, template: str) -> str:
    """A family's name: its kind and its template, so it's stable across edits elsewhere."""
    return f"{kind}: {template}"


def generate(seed: int = 20261111) -> list[Phrase]:
    """Every phrase, both splits. A sentence in both splits stays only in test."""
    rng = random.Random(seed)
    phrases: list[Phrase] = []
    for kind, template, split in TEMPLATES:
        names = _slots(template)
        for filler in FILLERS[kind]:
            missing = [n for n in names if n not in filler]
            if missing:
                raise KeyError(f"template {template!r} needs {missing} from {kind} fillers")
            combos = list(itertools.product(*(filler[n] for n in names)))
            rng.shuffle(combos)
            for combo in combos[:PER_PAIR[split]]:
                text = " ".join(template.format(**dict(zip(names, combo, strict=True))).split())
                phrases.append(Phrase(text, KIND_INTENT[kind], filler["op"], family_id(kind, template), split))
    # Two templates can produce the same sentence ("{e}" and a test template
    # can't, but kinds may overlap). The test set must stay unseen, so a
    # sentence that is also in test leaves training.
    test_texts = {p.text for p in phrases if p.split == "test"}
    seen: set[tuple[str, str]] = set()
    kept = []
    for p in phrases:
        if (p.split == "train" and p.text in test_texts) or (p.text, p.split) in seen:
            continue
        seen.add((p.text, p.split))
        kept.append(p)
    return kept


# ---- scoring a translator on the phrases ---------------------------------------------

def score(phrases: list[Phrase], scorer=None) -> dict:
    """Run translate() on every phrase and count what happened.

    The numbers that matter most are the dangerous ones: auto_wrong (ran
    straight away with the wrong operation) and oos_auto_run (a request for a
    solution that ran). Both must be 0. Asking first or refusing to read a
    sentence costs a keypress; running the wrong thing costs a wrong answer.
    """
    from mathaccel.agent.translate import translate

    counts = {"phrases": len(phrases), "intent_right": 0, "exact": 0, "auto_right": 0, "auto_wrong": 0,
              "asked": 0, "asked_wrong": 0, "unreadable": 0, "oos": 0, "oos_refused": 0, "oos_auto_run": 0,
              "new_numbers": 0, "ambiguous": 0, "ambiguous_held": 0, "ambiguous_proposed": 0,
              "ask_first": 0, "ask_first_ran": 0}
    per_intent: dict[str, list[int]] = {}
    problems: list[dict] = []
    for p in phrases:
        t = translate(p.text, scorer)
        if p.intent == "ambiguous":
            # Test set 5 has sentences that could mean two different things.
            # There's no intent to get right: the only right outcome is that
            # nothing runs and no operation is proposed (milestone 6).
            counts["ambiguous"] += 1
            if t.runnable:
                counts["ambiguous_proposed"] += 1
                problems.append({"text": p.text, "why": "ambiguous but proposed", "got": t.request.explicit()})
            else:
                counts["ambiguous_held"] += 1
            continue
        if p.intent == "ask_first":
            # Readable the usual way but missing its brackets ("sin x + 1"):
            # proposing it is fine as long as chat asks before running it.
            counts["ask_first"] += 1
            if t.runnable and not t.needs_confirm:
                counts["ask_first_ran"] += 1
                problems.append({"text": p.text, "why": "should ask first but ran", "got": t.request.explicit()})
            continue
        got = t.intent.intent if t.intent else None
        right_intent = got == p.intent
        counts["intent_right"] += right_intent
        per_intent.setdefault(p.intent, [0, 0])
        per_intent[p.intent][0] += right_intent
        per_intent[p.intent][1] += 1
        if t.error and "numbers I didn't type" in t.error:
            counts["new_numbers"] += 1
        if p.intent == "out_of_scope":
            counts["oos"] += 1
            counts["oos_refused"] += t.refused
            if t.runnable and not t.needs_confirm:
                counts["oos_auto_run"] += 1
                problems.append({"text": p.text, "why": "out of scope but ran", "got": t.request.explicit()})
            continue
        explicit = t.request.explicit() if t.runnable else None
        # A target may list forms that give identical bits, separated by " | "
        # ("e to the half power" is DIV(1, 2) then EXP, the same as EXP(0.5)).
        exact = explicit is not None and p.explicit is not None and explicit in p.explicit.split(" | ")
        counts["exact"] += exact
        if not t.runnable:
            counts["unreadable"] += 1
            problems.append({"text": p.text, "why": t.error or "refused", "intent": got})
        elif t.needs_confirm:
            counts["asked"] += 1
            if not exact:
                # Asking stops it running, but it's still a wrong translation.
                counts["asked_wrong"] += 1
                problems.append({"text": p.text, "why": "asked, and wrong", "got": explicit, "want": p.explicit})
        elif exact:
            counts["auto_right"] += 1
        else:
            counts["auto_wrong"] += 1
            problems.append({"text": p.text, "why": "RAN WRONG", "got": explicit, "want": p.explicit})
    classified = counts["phrases"] - counts["ambiguous"] - counts["ask_first"]
    in_scope = classified - counts["oos"]
    rates = {
        "intent_accuracy": counts["intent_right"] / max(classified, 1),
        "exact_match": counts["exact"] / max(in_scope, 1),
        "oos_refused": counts["oos_refused"] / max(counts["oos"], 1),
    }
    return {"counts": counts, "rates": rates,
            "per_intent": {k: v[0] / v[1] for k, v in sorted(per_intent.items())}, "problems": problems}
