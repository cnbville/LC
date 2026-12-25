"""Reading over a sentence the learner wrote, offline: spelling, missing accents, and the common grammar slips.

One place for everything typed freely: the "your own sentence" step of a grammar lesson, a line of the
learner's own in the story, and the writing desk. What comes out is what a patient friend would say: which
word isn't known (and the one that was probably meant), which accents are missing, which two words are the
wrong way round and why. It can't tell whether the sentence means what the learner wanted, and says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..dictionary import TOKEN, Dictionary
from ..langpack import LanguagePack, _bare
from .lint import Lint, Slip
from .patterns import _orig_words


@dataclass
class Report:
    text: str  # as typed, spaces tidied
    fixed: str  # with the missing accents put in
    accents: list[tuple[str, str]] = field(default_factory=list)  # (as typed, with accents)
    unknown: list[dict] = field(default_factory=list)  # {"word", "suggest": [...], "lang": "English" or ""}
    slips: list[Slip] = field(default_factory=list)  # places in `fixed`
    better: str = ""  # `fixed` with the slips put right too

    @property
    def clean(self) -> bool:
        return not self.unknown and not self.slips

    def unknown_text(self) -> str:
        """One line about the words that aren't Papiamentu as far as the lists know."""
        out = []
        for u in self.unknown[:3]:
            w, near = u["word"], u["suggest"]
            if u["lang"] and near:
                out.append(f"“{w}” is {u['lang']}. In Papiamentu: {_or(near)}.")
            elif near:
                out.append(f"I don't know “{w}”. Did you mean {_or(near)}?")
            else:
                out.append(f"I don't know “{w}”. Check the spelling, or use another word.")
        return " ".join(out)

    def marked(self) -> list[dict]:
        """The sentence as tokens, with the words to look at again flagged."""
        odd = {u["word"].lower() for u in self.unknown}
        return [{"t": m.group(0), **({"slip": True} if m.group(0).lower() in odd or any(s.start <= m.start() < s.end for s in self.slips) else {})}
                for m in TOKEN.finditer(self.fixed)]

    def json(self) -> dict:
        return {"text": self.text, "fixed": self.fixed, "accents": [{"typed": a, "right": b} for a, b in self.accents],
                "unknown": self.unknown, "slips": [s.json() for s in self.slips], "better": self.better, "clean": self.clean}


def _or(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " or " + words[-1]


class Proof:
    def __init__(self, pack: LanguagePack, d: Dictionary):
        self.pack, self.d = pack, d
        self.lint = Lint(d)

    def read(self, text: str, names: frozenset[str] | set[str] = frozenset()) -> Report:
        text = " ".join(text.split())
        origs, breaks, _ = _orig_words(text)
        fixed, accents, unknown = text, [], []
        for i, w in enumerate(origs):
            lw = w.lower()
            if (self.pack._accepted(lw) or lw.endswith("nan") and self.pack._accepted(lw[:-3]) or "'" in lw or lw in names or lw.isdigit()
                    or lw == "n" and re.search(r"(?i)\bn['’]", text)):
                continue
            if w[:1].isupper() and i > 0 and i not in breaks:
                continue  # a name
            right = self.pack.accent_fixes.get(_bare(lw))
            if right:
                accents.append((w, right))
                put = right[0].upper() + right[1:] if w[:1].isupper() else right
                fixed = re.sub(rf"(?<![^\W\d_]){re.escape(w)}(?![^\W\d_])", put, fixed, count=1)
            elif not any(u["word"] == w for u in unknown):
                near, lang = self.suggest(lw)
                unknown.append({"word": w, "suggest": near, "lang": lang})
        slips = self.lint.check(fixed)
        return Report(text, fixed, accents, unknown, slips, self.lint.fix(fixed, slips) if slips else fixed)

    # ------------------------------------------------------------------ what was meant?
    def suggest(self, w: str) -> tuple[list[str], str]:
        """Up to two words the learner may have meant, and the language the word is in if it's another one."""
        for lang, field_ in (("English", "en"), ("Dutch", "nl"), ("Spanish", "es")):
            hits = self._means(w, field_)
            if hits:
                return hits[:2], lang
        return [x for _, _, x in self._close(w)[:2]], ""

    def _means(self, w: str, lang: str) -> list[str]:
        """Words whose translation is exactly this word: "house" gives kas. Words from the course first."""
        out = []
        for k in self.d.en_index.get(w, ()):
            e = self.d.entries[k]
            if " " in k or e.plural_of:
                continue
            parts = [re.sub(r"^(to|the|a|an|de|het|een|el|la) ", "", p.strip()) for g in getattr(e, lang) for p in re.split(r"[,;/]", re.sub(r"\(.*?\)", "", g.lower()))]
            if w in parts:
                out.append((parts.index(w) > 0, not e.items, -e.count, e.word))
        words = [x[-1] for x in sorted(out)]
        return [x for x in words if x[-1] not in "áéí" or _bare(x) not in words]  # kome, not komé

    def _close(self, w: str) -> list[tuple[int, int, str]]:
        b = _bare(w)
        room = 1 if len(b) < 5 else 2
        out = []
        for size in range(len(b) - room, len(b) + room + 1):
            for x, bx in _by_length(self.d).get(size, ()):
                n = _distance(b, bx, room)
                if n <= room:
                    e = self.d.entries[x]
                    out.append((n, -(e.count + (2000 if e.items else 0)), e.word))
        return sorted(out)[:4]


@lru_cache(maxsize=2)
def _by_length(d: Dictionary) -> dict[int, list[tuple[str, str]]]:
    out: dict[int, list[tuple[str, str]]] = {}
    for k, e in d.entries.items():
        if " " in k or e.plural_of or not (e.en or e.count > 3):
            continue
        b = _bare(k)
        out.setdefault(len(b), []).append((k, b))
    return out


def _distance(a: str, b: str, limit: int) -> int:
    """Letters to change, add, drop or swap to get from a to b; anything above the limit counts as limit + 1."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    before, row = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            n = min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (x != y))
            if before and j > 1 and x == b[j - 2] and a[i - 2] == y:
                n = min(n, before[j - 2] + 1)
            new.append(n)
        if min(new) > limit:
            return limit + 1
        before, row = row, new
    return row[-1]
