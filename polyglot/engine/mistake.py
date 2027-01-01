"""What exactly went wrong in an answer, said about the answer itself.

A wrong try gets a remark about the learner's own words: a word left out (and where), a word that isn't in the
sentence, one word in the wrong place. Before the last try the remark says where to look without giving the answer
away; after it, it says plainly what was wrong. Nothing here knows the language: it compares words.
"""
from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Callable

Gloss = Callable[[str], str]
ORDER_RULE = re.compile(r"\b(comes?|goes?|go|stays?)\b.{0,12}\b(after|before|first|last|end|front)\b", re.I)


def _q(w: str) -> str:
    return f"“{w}”"


def _list(ws: list[str]) -> str:
    ws = [_q(w) for w in ws]
    return ws[0] if len(ws) == 1 else ", ".join(ws[:-1]) + " and " + ws[-1]


def _with_gloss(w: str, gloss: Gloss | None, why: dict[str, str] | None = None) -> str:
    if why and w in why:  # a rule of the sentence explains it better than a dictionary word would
        return _q(w)
    g = short_gloss(gloss(w)) if gloss else ""
    return f"{_q(w)} ({g})" if g else _q(w)


def short_gloss(g: str) -> str:
    """The first sense of a dictionary gloss, without its brackets: "is, am, are (never ...); be" -> "is, am, are"."""
    g = re.sub(r"\s*\([^)]*\)", "", g.split(";")[0]).strip()
    return g


def _is_subsequence(short: list[str], long: list[str]) -> bool:
    it = iter(long)
    return all(any(x == y for y in it) for x in short)


def _where(got: list[str], i: int) -> str:
    """Where a word goes, in the learner's own line: before position i of `got`."""
    if not got:
        return ""
    if i <= 0:
        return f", before {_q(got[0])}"
    if i >= len(got):
        return f", after {_q(got[-1])}"
    return f", between {_q(got[i - 1])} and {_q(got[i])}"


def _one_moved(got: list[str], goal: list[str]) -> tuple[str, int] | None:
    """If moving a single word puts the line right: that word and where in `goal` it belongs."""
    for i, w in enumerate(got):
        rest = got[:i] + got[i + 1:]
        for j in range(len(goal)):
            if goal[j] == w and rest[:j] + [w] + rest[j:] == goal:
                return w, j
    return None


def best_goal(got: list[str], goals: list[list[str]]) -> list[str]:
    """The right answer that the learner's line comes closest to."""
    return max(goals, key=lambda g: (SequenceMatcher(None, got, g, autojunk=False).ratio(), -abs(len(g) - len(got))))


def tile_mistake(got: list[str], goals: list[list[str]], *, final: bool, gloss: Gloss | None = None,
                 why: dict[str, str] | None = None) -> dict:
    """What is wrong with a line of tiles. `goals`: every right order, the usual one first. `why`: for a word, what it
    does in this sentence (a rule it is part of); said after the last try in place of a bare dictionary meaning.

    Returns {"text": the remark, "words": the words it is about}. `final`: the answer is shown next, so say it plainly.
    """
    order_slip = bool(got) and sorted(w.lower() for w in got) in [sorted(w.lower() for w in g) for g in goals]
    # A word left out needs what it means here; a rule about word order only helps when the order was the slip.
    why = {w: n for w, n in (why or {}).items() if order_slip or not ORDER_RULE.search(n)}
    out = _tile_mistake(got, goals, final=final, gloss=gloss, why=why)
    if final and why:
        notes = list(dict.fromkeys(why[w] for w in out["words"] if w in why))
        if notes:
            out["text"] += " " + " ".join(n if n.endswith(".") else n + "." for n in notes)
    return out


def _tile_mistake(got: list[str], goals: list[list[str]], *, final: bool, gloss: Gloss | None, why: dict[str, str] | None) -> dict:
    got = [w.lower() for w in got]
    goal = best_goal(got, [[w.lower() for w in g] for g in goals])
    missing = list((Counter(goal) - Counter(got)).elements())
    extra = list((Counter(got) - Counter(goal)).elements())
    missing = [w for w in dict.fromkeys(goal) if w in missing]  # in sentence order
    extra = [w for w in dict.fromkeys(got) if w in extra]
    words = [*missing, *extra]

    if not got:
        return {"text": "Nothing placed yet.", "words": []}

    # Same words, other order.
    if not missing and not extra:
        moved = _one_moved(got, goal)
        if moved:
            w, j = moved
            if final:
                where = "at the start" if j == 0 else f"right after {_q(goal[j - 1])}"
                return {"text": f"All the right words, but {_q(w)} goes {where}.", "words": [w]}
            return {"text": f"All the right words. Only {_q(w)} is in the wrong place: where does it go?", "words": [w]}
        k = next(i for i, (a, b) in enumerate(zip(got, goal)) if a != b)
        words = [got[k]]
        if final:
            start = f"The first {k} are right, then it goes off" if k > 1 else "The first one is right, then it goes off" if k else "It goes off from the start"
            return {"text": f"All the right words, in another order. {start}.", "words": words}
        start = (f"The first {k} are right; what comes after {_q(got[k - 1])}?" if k > 1 else
                 f"The first one is right; what comes after {_q(got[0])}?" if k else "Which word does it start with?")
        return {"text": f"All the right words, but not in this order. {start}", "words": words}

    parts: list[str] = []
    rest_right = _is_subsequence([w for w in got if w not in extra], goal)

    # Words that aren't in the sentence: those are the learner's, so name them.
    if extra:
        if final:
            glossed = [_with_gloss(w, gloss, why) for w in extra]
            one = len(extra) == 1
            parts.append(f"{glossed[0] if one else ', '.join(glossed[:-1]) + ' and ' + glossed[-1]} {'is' if one else 'are'} not in this sentence.")
        else:
            parts.append(f"{_list(extra)} {'doesn’t' if len(extra) == 1 else 'don’t'} belong in this sentence.")

    # Words left out.
    if missing:
        if final and len(missing) > 2:
            parts.append(f"{len(missing)} words are missing.")
        elif final:
            parts.append(f"You left out {', '.join(_with_gloss(w, gloss, why) for w in missing[:-1]) + ' and ' if len(missing) > 1 else ''}{_with_gloss(missing[-1], gloss, why)}.")
        else:
            kept = [w for w in got if w not in extra]
            if kept == goal[:len(kept)] and not extra:
                n = len(goal) - len(kept)
                parts.append(f"Right so far. {'One more word' if n == 1 else f'{n} more words'} to go.")
            else:
                # Where the first missing word goes, in the learner's own line.
                ops = SequenceMatcher(None, kept, goal, autojunk=False).get_opcodes()
                at = next((i1 for tag, i1, _, j1, j2 in ops if tag in ("insert", "replace") and set(goal[j1:j2]) & set(missing)), None)
                n = len(missing)
                lead = "The order is right, but " if rest_right and not extra else ""
                what = "one word is missing" if n == 1 else f"{n} words are missing"
                where = _where(kept, at) if at is not None and n == 1 else ""
                tail = "" if rest_right or extra else ", and the order isn't right yet"
                sentence = lead + what + where + tail + "."
                parts.append(sentence[0].upper() + sentence[1:])

    if not final and extra and not missing:
        parts.append("The rest is right." if rest_right else "And the order isn't right yet.")
    elif not final and extra and missing:
        parts.append("Look at the English again: which word says that?")
    return {"text": " ".join(parts), "words": words}


def sentence_mistake(chosen: str, right: str, words_of: Callable[[str], list[str]]) -> str:
    """Where a chosen sentence differs from the right one, word for word."""
    a, b = words_of(chosen), words_of(right)
    ops = [o for o in SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
    if not ops or len(ops) > 2:
        return ""
    out = []
    for tag, i1, i2, j1, j2 in ops:
        yours, theirs = " ".join(a[i1:i2]), " ".join(b[j1:j2])
        if tag == "replace":
            out.append(f"yours has {_q(yours)} where it needs {_q(theirs)}")
        elif tag == "delete":
            out.append(f"yours has {_q(yours)} too many")
        else:
            out.append(f"yours leaves out {_q(theirs)}")
    text = "; ".join(out)
    return text[0].upper() + text[1:] + "."


def word_mistake(chosen: str, gloss: Gloss, *, right: str = "", known: bool = True) -> str:
    """What the learner's own word means, so they can see why it doesn't fit."""
    chosen = chosen.strip()
    if not chosen:
        return ""
    g = gloss(chosen)
    if g and g != gloss(right):
        return f"{_q(chosen)} means “{short_gloss(g)}”."
    if right and SequenceMatcher(None, chosen.lower(), right.lower()).ratio() >= 0.75:
        return f"{_q(chosen)} is close: check the spelling."
    if not g and not known:
        return f"{_q(chosen)} isn't a word I know."
    return ""
