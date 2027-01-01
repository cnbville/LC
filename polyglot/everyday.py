"""Everyday Papiamentu: the short forms people say and text, and what each one stands for.

The course writes the full forms (mi a, pa abo, awor). Songs, chats and blogs often don't (m'a, p'abo, awo), so a
learner who types a short form hasn't made a mistake. Here a line is written out in full, word by word, with a note
of which typed word each full word comes from: both sides of a comparison go through it, and then they can be held
next to each other. The list, and the rules for the page "How people really say it", are in the pack's everyday.yaml;
how common each form is was counted in everyday_usage.yaml.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import lru_cache

from .langpack import PACKS_DIR, read_yaml

VOWEL = "aeiouáéíóúàèìòùü"
MELTS = {"t": "ta", "p": "pa", "k": "ku", "n": "na"}  # in front of a vowel: t'otro is ta otro
TENS = ("bint'i", "trint'i", "kuarent'i", "sinkuent'i", "sesent'i", "setent'i", "ochent'i", "nobent'i", "shent'i")  # trint'i dos: and, not of
WHOLE = (("tabata", "tin", "tabatin"), ("ta'tin", "", "tabatin"), ("mes", "ora", "mesora"), ("awor", "aki", "aworaki"))  # written apart and as one


@dataclass
class Everyday:
    short: dict[str, tuple[list[str], str]] = field(default_factory=dict)  # "m'a" -> (["mi", "a"], "I (did)")
    only_before: dict[str, set[str]] = field(default_factory=dict)
    loose_ta: set[str] = field(default_factory=set)
    in_print: set[str] = field(default_factory=set)
    ways: list[dict] = field(default_factory=list)
    known: Callable[[str], int] = lambda w: 0  # how often a word turns up in real text, 0 for no word at all

    # ------------------------------------------------------------------ one word
    def parts(self, word: str, after: str | None = None) -> list[str]:
        """What a short form stands for, or nothing when it isn't one. after: the word behind it, when that is known."""
        w = word.lower().replace("’", "'")
        if w in self.only_before and after is not None and after not in self.only_before[w]:
            return []
        if w in self.short:
            return list(self.short[w][0])
        if w == "n'":
            return ["no"]
        if "'" not in w or not (tail := w.partition("'")[2]):
            return []
        head = w.partition("'")[0]
        if tail == "n" and head:  # e'n, ami'n
            return [head, "no"]
        if head in MELTS and tail[:1] in VOWEL and tail not in ("é", "i"):  # p'otro; p'é is pa and e, written the way the course does
            return [MELTS[head], tail]
        if tail == "i" and w not in TENS:  # kamin'i, aw'i: the word that fits, the most common one first
            stem = max((head + end for end in ("a", "u", "i", "o", "e", "á", "é", "í", "s", "r", "")), key=self.known)
            return [stem, "di"] if self.known(stem) else []
        return []

    def meaning(self, word: str) -> str:
        """The English of a form from the list."""
        w = word.lower().replace("’", "'")
        return self.short[w][1] if w in self.short else ""

    # ------------------------------------------------------------------ a line
    def full(self, words: list[str]) -> tuple[list[str], list[int]]:
        """The line with every short form written out, and for each word there the place of the one it comes from."""
        out: list[str] = []
        back: list[int] = []
        for i, w in enumerate(words):
            after = words[i + 1] if i + 1 < len(words) else ""
            if w == "n":  # mi n' sa: the apostrophe isn't read as part of the word
                more = ["no"]
            elif w == "ta" and after in self.loose_ta:
                more = []
            else:
                more = self.parts(w, after) or [w]
            for x in more:
                out.append(x)
                back.append(i)
        for a, b, one in WHOLE:
            i = 0
            while i < len(out):
                if out[i] == a and (not b or i + 1 < len(out) and out[i + 1] == b):
                    out[i:i + (2 if b else 1)] = [one]
                    back[i:i + (2 if b else 1)] = [back[i]]
                i += 1
        return out, back

    def text(self, text: str) -> tuple[str, list[int]]:
        """The same for a line as it's written, with its capitals, commas and full stops."""
        from .dictionary import TOKEN, WORDLIKE, words_of

        words, n, out = words_of(text), -1, []
        places: list[int] = []
        for t in TOKEN.findall(text):
            if not WORDLIKE.match(t):
                out.append("" if t.strip() in ("'", "’") and n >= 0 and words[n] == "n" else t)
                continue
            n += 1
            more = ["no"] if words[n] == "n" else self.parts(words[n], words[n + 1] if n + 1 < len(words) else "")
            if more:
                new = " ".join(more)
                t = new[0].upper() + new[1:] if t[:1].isupper() else new
            out.append(t)
            places += [n] * max(1, len(more))
        return "".join(out), places

    def used(self, words: list[str]) -> list[tuple[str, str]]:
        """The short forms in a line, each with what it stands for."""
        out = []
        for i, w in enumerate(words):
            more = ["no"] if w == "n" else self.parts(w, words[i + 1] if i + 1 < len(words) else "")
            if more and w != "bin":  # bin is as much at home in a newspaper
                out.append(("n'" if w == "n" else w, " ".join(more)))
        return list(dict.fromkeys(out))

    def note(self, typed: list[str], model: list[str]) -> str:
        """About a line that's right once both are written out: which form is short for what."""
        mine = [x for x in self.used(typed) if x[0] not in model]
        theirs = [x for x in self.used(model) if x[0] not in typed]
        say = lambda rows: _and([f"“{a}” for “{b}”" for a, b in rows[:3]])
        out = []
        if mine:
            out.append(f"Said the short way: {say(mine)}.")
        if theirs:
            out.append(f"People often say it shorter: {say(theirs)}.")
        gone = [b for a, b in zip(model, model[1:]) if a == "ta" and b in self.loose_ta and "ta " + b not in " ".join(typed)]
        more = [b for a, b in zip(typed, typed[1:]) if a == "ta" and b in self.loose_ta and "ta " + b not in " ".join(model)]
        for v in dict.fromkeys(gone + more):
            out.append(f"Both are said: “ta {v}” and just “{v}”.")
        for a, b, one in WHOLE:
            if b and (one in model and f"{a} {b}" in " ".join(typed)) and one != "aworaki":
                out.append(f"Most people write it as one word: “{one}”.")
        return " ".join(out)


def _and(xs: Iterable[str]) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


@lru_cache(maxsize=4)
def read_everyday(pack_name: str) -> Everyday:
    """The pack's list. Without one the pack has no short forms, and nothing changes."""
    path = PACKS_DIR / pack_name / "everyday.yaml"
    if not path.exists():
        return Everyday()
    raw = read_yaml(path)
    short = {}
    for w, line in raw["short"].items():
        whole, _, en = str(line).partition(" | ")
        short[str(w)] = (whole.split(), en.strip())
    return Everyday(short, {w: set(str(x).split()) for w, x in raw.get("only_before", {}).items()},
                    set(raw.get("loose_ta", "").split()), set(raw.get("in_print", "").split()), raw.get("ways", []))


def ways(pack_name: str) -> list[dict]:
    """How people really say it: each way with its examples, and how often it was found in songs, blogs and the news."""
    usage = read_yaml(PACKS_DIR / pack_name / "everyday_usage.yaml")["points"]
    out = []
    for w in read_everyday(pack_name).ways:
        share = {}
        for name, sources in (("songs", ["songs"]), ("blogs", ["blogs"]), ("news", ["news"])):
            full = sum(usage[p]["counts"][s]["standard"] for p in w["counts"] for s in sources)
            short = sum(usage[p]["counts"][s]["everyday"] for p in w["counts"] for s in sources)
            share[name] = {"pct": round(100 * short / (full + short)) if full + short else 0, "short": short, "all": full + short}
        pairs = [dict(zip(("full", "short", "en"), (x.strip() for x in p.split("|")))) for p in w["pairs"]]
        out.append({"id": w["id"], "title": w["title"], "text": w["text"], "pairs": pairs, "share": share, "learn": w.get("learn") or ""})
    return out
