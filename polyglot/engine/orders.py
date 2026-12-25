"""Word orders that are just as right as the one in the bank.

"Awe mi ta traha" and "Mi ta traha awe" are the same sentence said two ways. When a learner puts the
tiles in the other order, that is right, not wrong. Only changes that are always possible are made
here: moving a time word between the start and the end, a "please" or a name at either end.
Anything rarer is written next to the sentence in the course file.
"""

from __future__ import annotations

import re

_DAYS = ["djaluna", "djamars", "djárason", "djaweps", "djabièrnè", "djasabra", "djadumingu"]
TIME = [
    *_DAYS, "awe", "mañan", "ayera", "awor", "aworaki", "anochi", "mainta", "atardi", "mèrdia", "awe mainta", "awe nochi", "awe atardi",
    "awe mèrdia", "ayera mainta", "ayera nochi", "ayera atardi", "mañan mainta", "mañan nochi", "mañan atardi", "tur dia", "tur mainta",
    "tur atardi", "tur anochi", "tur siman", "tur aña", "kada dia", "kada mainta", "kada siman", "kada aña", "otro siman", "otro aña",
    "otro luna", "siman pasá", "aña pasá", "luna pasá", "e siman aki", "e aña aki", "e luna aki", "tin biaha", "un dia",
    *[f"{a} {d}" for a in ("tur", "otro", "kada") for d in _DAYS], *[f"{d} mainta" for d in _DAYS], *[f"{d} atardi" for d in _DAYS],
    *[f"{d} anochi" for d in _DAYS],
]
_TIME = sorted({tuple(t.split()) for t in TIME}, key=len, reverse=True)
_VOCATIVE = {"mama", "tata", "dushi", "amigu", "djuna", "ruman", "wela", "welo", "bisiña", "tanta", "tio", "dòkter"}
_VOC2 = {("tante", "mira"), ("shon", "rudy"), ("mener", "eduard")}
_QUESTION = {"kiko", "ken", "kon", "unda", "pakiko", "kuantu", "kua", "dikon", "ki", "ta", "si", "ora", "ounke", "maske", "komo", "mientras", "miéntras"}
_JOIN = {"i", "ma", "pasobra", "anto", "òf", "ku", "si", "ora", "ounke", "maske", "despues"}


def _lead(ws: list[str]) -> int:
    """How many words of a time expression the sentence starts with."""
    return next((len(t) for t in _TIME if tuple(ws[:len(t)]) == t), 0)


def _tail(ws: list[str]) -> int:
    return next((len(t) for t in _TIME if tuple(ws[-len(t):]) == t), 0)


def orders(text: str, words: list[str]) -> list[list[str]]:
    """Other orders of the same words (as written on the tiles) that say the same thing."""
    low = [w.lower() for w in words]
    n = len(low)
    out: list[list[str]] = []
    if n < 3:
        return out
    question = text.strip().endswith("?")
    parts = len(re.findall(r"[.?!;:]+(?=\s)", text.strip()))
    body = low
    if not parts and body[0] not in _QUESTION and not (_JOIN & set(body[1:-1])):
        a, b = _lead(body), _tail(body)
        if a and not b and n - a >= 2 and not question:
            out.append(words[a:] + words[:a])
        if b and not a and n - b >= 2 and not question:
            out.append(words[-b:] + words[:-b])
    if not parts:
        if tuple(low[-2:]) == ("por", "fabor"):
            out.append(words[-2:] + words[:-2])
        if tuple(low[:2]) == ("por", "fabor"):
            out.append(words[2:] + words[:2])
        m = re.match(r"^([^,]+), ([^,]+)$", text.strip().rstrip(".!?"))
        if m:
            k = len(re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", m.group(1)))
            for part, other in ((low[:k], low[k:]), (low[k:], low[:k])):
                if (len(part) == 1 and part[0] in _VOCATIVE or tuple(part) in _VOC2) and other:
                    out.append(words[k:] + words[:k])
                    break
    keep: list[list[str]] = []
    for o in out:
        if [w.lower() for w in o] != low and o not in keep:
            keep.append(o)
    return keep


def fit_case(words: list[str]) -> str:
    """The tiles as a sentence again, for "this order is right too"."""
    s = " ".join(words)
    return s[:1].upper() + s[1:]
