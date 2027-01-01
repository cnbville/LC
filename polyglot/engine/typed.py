"""A whole sentence typed in Papiamentu, held against the ways the course would say it.

Tiles give the words away; an empty line doesn't. So the answer is compared word by word with the sentence from the
bank, with the orders that are just as right (orders.py) and with other sentences that have the same English. Which
words count as the same is up to the caller: an accent may be missing, or another word may fit as well.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ..dictionary import TOKEN, WORDLIKE

ONE = 100  # a word too many or too few; a wrong word costs a trace more than that
# same(typed words, i, model words, j): None if word i is not word j, else what to say about it ("" for nothing).
Same = Callable[[list[str], int, list[str], int], str | None]
# full(words): the same line with its short forms written out (m'a: mi a), and which word each one comes from.
Full = Callable[[list[str]], tuple[list[str], list[int]]]


@dataclass(slots=True)
class Held:
    """The typed words next to one model sentence."""

    words: list[str]
    goal: list[str]
    odd: list[str] = field(default_factory=list)  # per typed word: "" fits, "other" another word belongs here, "extra" none does
    missing: list[str] = field(default_factory=list)  # words of the model that nothing stands for
    notes: list[str] = field(default_factory=list)
    back: list[int] = field(default_factory=list)  # with short forms written out: which typed word each word comes from
    model: list[str] = field(default_factory=list)  # the model sentence as the course has it

    @property
    def off(self) -> int:
        return len(self.missing) + sum(bool(x) for x in self.odd)

    @property
    def right(self) -> bool:
        return not self.off

    @property
    def moved(self) -> bool:
        """All the right words, in an order that isn't right."""
        return self.off > 0 and sorted(self.words) == sorted(self.goal)

    @property
    def close(self) -> bool:
        """Most of it is there, so it may be a way of saying it that the course doesn't know."""
        return self.off * 2 <= max(len(self.words), len(self.goal))

    def marked(self, text: str) -> list[dict]:
        """The typed line as tokens, with the words that don't fit flagged."""
        odd = {self.back[i] if self.back else i for i, x in enumerate(self.odd) if x}
        out, n = [], -1
        for t in TOKEN.findall(text):
            word = bool(WORDLIKE.match(t))
            n += word
            out.append({"t": t, **({"slip": True} if word and n in odd else {})})
        return out


def hold(typed: list[str], goal: list[str], same: Same) -> Held:
    """The alignment with the fewest words that differ; of two equal ones, the one where more words fit."""
    n, m = len(typed), len(goal)
    fits = [[same(typed, i, goal, j) for j in range(m)] for i in range(n)]
    swap = lambda i, j: ONE + 1 if fits[i][j] is None else 0
    cost = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n, -1, -1):
        for j in range(m, -1, -1):
            if i == n or j == m:
                cost[i][j] = ONE * ((n - i) + (m - j))
            else:
                cost[i][j] = min(cost[i + 1][j + 1] + swap(i, j), cost[i + 1][j] + ONE, cost[i][j + 1] + ONE)
    out, i, j = Held(typed, goal), 0, 0
    while i < n or j < m:
        if i < n and j < m and cost[i][j] == cost[i + 1][j + 1] + swap(i, j):
            out.odd.append("other" if fits[i][j] is None else "")
            if fits[i][j]:
                out.notes.append(fits[i][j])
            i, j = i + 1, j + 1
        elif i < n and cost[i][j] == cost[i + 1][j] + ONE:
            out.odd.append("extra")
            i += 1
        else:
            out.missing.append(goal[j])
            j += 1
    return out


def closest(typed: list[str], goals: list[list[str]], same: Same, full: Full | None = None) -> Held:
    """Held against every way of saying it; the first one wins a tie, and that is the bank's own sentence. What isn't
    right as it stands is held once more with every short form written out on both sides: m'a is mi a."""
    def best(mine: list[str], write: Callable[[list[str]], list[str]]) -> Held:
        found = []
        for g in goals:
            model = [w.lower() for w in g]
            h = hold(mine, write(model), same)
            h.model = model
            found.append(h)
        return min(found, key=lambda h: h.off)

    got = best(typed, lambda g: g)
    if got.right or full is None:
        return got
    words, back = full(typed)
    wide = best(words, lambda g: full(g)[0])
    if wide.off < got.off:
        wide.back = back
        return wide
    return got
