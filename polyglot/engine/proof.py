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

from .. import english
from ..dictionary import TOKEN, Dictionary
from ..langpack import LanguagePack, _bare
from .lint import Lint, Slip
from .patterns import _orig_words


@dataclass
class Report:
    text: str  # as typed, spaces tidied
    fixed: str  # with the missing accents put in
    accents: list[tuple[str, str]] = field(default_factory=list)  # (as typed, with accents)
    unknown: list[dict] = field(default_factory=list)  # {"word", "suggest": [...], "lang": "English", "the Aruban spelling" or "", "name": may be one}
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
            if u["lang"] == "the Aruban spelling":
                out.append(f"“{w}” is the Aruban spelling. On Curaçao: {_or(near)}.")
            elif u["lang"] and near:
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
            if lw in self.d.everyday.short:  # m'a, awo, pami: how people say it, and no mistake
                continue
            rather = self.pack.learner_slips.get(lw)
            if rather:
                unknown.append({"word": w, "suggest": [rather], "name": False,
                                "lang": "the Aruban spelling" if self.pack.aruban_to_curacao.get(lw) == rather.lower() else "not the everyday word"})
                continue
            if (self.pack._accepted(lw) or lw.endswith("nan") and self.pack._accepted(lw[:-3]) or "'" in lw or lw in names or lw.isdigit()
                    or lw == "n" and re.search(r"(?i)\bn['’]", text)):
                continue
            if w[:1].isupper() and (i > 0 and i not in breaks or lw in self.pack.first_names):
                continue  # a name
            right = self.pack.accent_fixes.get(_bare(lw))
            if right:
                accents.append((w, right))
                put = right[0].upper() + right[1:] if w[:1].isupper() else right
                fixed = re.sub(rf"(?<![^\W\d_]){re.escape(w)}(?![^\W\d_])", put, fixed, count=1)
            elif not any(u["word"] == w for u in unknown):
                near, lang = self.suggest(lw)
                unknown.append({"word": w, "suggest": near, "lang": lang, "name": w[:1].isupper()})  # it could be somebody's name
        slips = self.lint.check(fixed)
        return Report(text, fixed, accents, unknown, slips, self.lint.fix(fixed, slips) if slips else fixed)

    # ------------------------------------------------------------------ what was meant?
    def suggest(self, w: str) -> tuple[list[str], str]:
        """Up to two words the learner may have meant, and the language the word is in if it's another one."""
        aruban = self._aruban(w)
        foreign = [(hits, lang) for lang, field_ in (("English", "en"), ("Dutch", "nl"), ("Spanish", "es")) if (hits := self._means(w, field_))]
        for hits, lang in foreign:  # "casa" is Spanish for kas before it is Aruban for kasá
            if any(self.d.entries[h.lower()].items for h in hits):  # "come" is English for bini and Aruban for kome
                return [*hits[:1], *(a for a in aruban[:1] if a not in hits and self.d.entries.get(a.lower()) and self.d.entries[a.lower()].items),
                        *hits[1:]][:2], lang
        if aruban:
            return aruban, "the Aruban spelling"
        if foreign:
            return foreign[0][0][:2], foreign[0][1]
        return [x for _, _, x in self._close(w)[:2]], ""

    def _aruban(self, w: str) -> list[str]:
        """Curaçao words that Aruba writes this way: pisca is both piská (fish) and piska (to fish)."""
        if w in self.d.entries or w not in self.d.by_aruba:
            return []
        same = [e for e in self.d.entries.values() if e.aruba and e.aruba.lower() == w and not e.plural_of]
        same = [e for e in same if e.items or e.word[-1] not in "áéí" or not any(_bare(e.word) == x.word for x in same)]
        return [e.word for e in sorted(same, key=lambda e: (not e.items, -e.count))][:2] or [self.d.by_aruba[w]]

    def _means(self, w: str, lang: str) -> list[str]:
        """Words whose translation is exactly this word: "house" gives kas. Words from the course first."""
        out = []
        for k in self.d.en_index.get(w, ()):
            e = self.d.entries[k]
            if " " in k or e.plural_of or e.form_of:
                continue
            parts = [re.sub(r"^(to|the|a|an|de|het|een|el|la) ", "", p.strip()) for g in getattr(e, lang) for p in re.split(r"[,;/]", re.sub(r"\(.*?\)", "", g.lower()))]
            if w in parts:
                out.append((parts.index(w) > 0, not e.items, -e.count, e.word))
        words = [x[-1] for x in sorted(out)]
        if lang == "en" and (base := english.bases(frozenset(self.d.english_verbs)).get(w)):
            # "bought" and "eating" are buy and eat: kumpra, kome. But a meeting is a reunion first.
            own = [x for x in words if self.d.entries[x.lower()].items]
            words = list(dict.fromkeys([*own, *self._means(base, lang), *words]))
        # kome, not komé; but fish is piská, which the course teaches, and not only piska (to fish).
        taught = lambda x: bool(self.d.entries[x.lower()].items)
        return [x for x in words if x[-1] not in "áéí" or _bare(x) not in words or taught(x) and not taught(_bare(x))]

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
