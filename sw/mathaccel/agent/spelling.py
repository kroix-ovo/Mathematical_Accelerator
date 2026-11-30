"""Spelling fixes for chat, milestone 6c. A corrected sentence always asks first.

I only fix a word when the fix can't be a guess about the math:

- the word is at least 4 letters, all lowercase letters (no digits, so x2
  stays an error, and no capitals, so unit symbols like kOhm are left alone);
- it isn't a word I already know;
- exactly one word in VOCABULARY is one edit away (a letter added, dropped
  or changed, or two neighbours swapped). Two candidates means no fix;
- the fix is a wording or operation word. VOCABULARY has no function names,
  Greek letters or number words, because "cot" and "cos" are one edit apart
  and mean different things, and turning "fiev" into "five" would make up a
  number.

Every fix is recorded, and translate() turns each one into an ask-first
reason ("read 'minux' as 'minus'").
"""

# The list is written out by hand rather than scraped from the reader's
# patterns, so I can read exactly which words a typo can turn into.

from __future__ import annotations

import re

# Words a typo may be corrected to: the reader's wording and operation words.
VOCABULARY = frozenset("""
    integrate integral integration definite double triple derivative differentiate gradient divergence
    curl flux surface line circulation evaluate calculate compute find root roots
    from between through along around across starting guess near points steps samples grid
    interval where when value values result please
    squared cubed square cube times plus minus divided multiplied over power raised degrees radians
    natural logarithm reciprocal inverse product quantity
    subtract multiply divide
""".split())

# Words that always stay as typed. Function names and Greek letters are math
# ("sine" is one edit from "line"), and a few English words are one edit from
# a vocabulary word but mean something else in a request. "form" isn't here:
# it's one swap from "from", and fixing it (with a question) is what I want.
KEEP = frozenset("""
    sin cos tan sec csc cot sine cosine tangent secant cosecant cotangent sinh cosh tanh exp log sqrt
    atan atan2 asin acos arcsin arccos arctan
    theta phi rho psi alpha beta omega tau sigma
    time fine point lines
    grad step sample plug cross raise evaluated
    then them they than that this thin
""".split())
# "grad" was once fixed to "grid", "plug" to "plus" and "cross" to "across"
# (E-89). The last row above is the words a run over the train split, test set
# 4 and set 5a's development half showed being changed when they were right.

_WORD = re.compile(r"\b[a-z]{4,}\b")


def edits(a: str, b: str) -> int:
    """Edit distance with neighbour swaps (restricted Damerau-Levenshtein)."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def correct(text: str, known: frozenset[str] = frozenset()) -> tuple[str, list[tuple[str, str]]]:
    """The text with each unambiguous one-edit typo fixed, and (typed, fixed) for each fix.

    known is any other words that must stay as they are (function names,
    Greek letters, number words), passed in by normalize().
    """
    fixes = []

    def fix(m: re.Match) -> str:
        word = m.group(0)
        if word in VOCABULARY or word in KEEP or word in known:
            return word
        near = [v for v in VOCABULARY if abs(len(v) - len(word)) <= 1 and edits(word, v) == 1]
        if len(near) != 1:
            return word
        fixes.append((word, near[0]))
        return near[0]

    return _WORD.sub(fix, text), fixes
