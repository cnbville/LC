"""Which sentences show an item in the meaning the course teaches.

Finding a word in a sentence is not enough: "Un bon dia" has "bon dia" in it but means "a good
day", "si" is "if" and not "yes", and "Tante Mira" has nothing to do with looking. A learner who has
to work a word out from its context needs a context that fits. So every item gets a list of uses:
the sentence, and exactly which of its words are the item.

A sentence counts as a use when
  - the item's written form is in it (and is not just a name, as in "Tante Mira");
  - the word is not hidden inside a fixed phrase with a meaning of its own ("bon bini", "di nada");
  - it passes the item's own rules in the pack's uses.yaml, if it has any;
  - for real sentences (news, government): the English shows the meaning.
Sentences written for one item (the "## item" blocks of item_sentences.txt) come first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import yaml

from ..dictionary import Dictionary, Sentence, words_of
from ..langpack import PACKS_DIR, Item, LanguagePack
from .patterns import _orig_words

_IRREGULAR = {
    "went": "go", "gone": "go", "came": "come", "ate": "eat", "eaten": "eat", "drank": "drink", "drunk": "drink", "saw": "see",
    "seen": "see", "slept": "sleep", "said": "say", "told": "tell", "gave": "give", "given": "give", "took": "take", "taken": "take",
    "got": "get", "bought": "buy", "sold": "sell", "thought": "think", "knew": "know", "known": "know", "found": "find",
    "left": "leave", "felt": "feel", "lost": "lose", "won": "win", "ran": "run", "sang": "sing", "sung": "sing", "wrote": "write",
    "written": "write", "spoke": "speak", "spoken": "speak", "heard": "hear", "sat": "sit", "stood": "stand", "brought": "bring",
    "made": "make", "did": "do", "done": "do", "had": "have", "has": "have", "was": "be", "were": "be", "is": "be", "are": "be",
    "am": "be", "children": "child", "kids": "child", "kid": "child", "men": "man", "women": "woman", "people": "person",
    "feet": "foot", "teeth": "tooth", "better": "good", "best": "good", "worse": "bad", "worst": "bad", "fell": "fall",
    "fallen": "fall", "broke": "break", "broken": "break", "forgot": "forget", "forgotten": "forget", "chose": "choose",
    "chosen": "choose", "began": "begin", "begun": "begin", "kept": "keep", "met": "meet", "paid": "pay", "sent": "send",
    "built": "build", "stole": "steal", "stolen": "steal", "threw": "throw", "thrown": "throw", "wore": "wear", "worn": "wear",
    "woke": "wake", "flew": "fly", "hid": "hide", "hidden": "hide", "grew": "grow", "grown": "grow", "taught": "teach",
    "caught": "catch", "held": "hold", "meant": "mean", "became": "become", "swam": "swim", "drove": "drive", "driven": "drive",
    "lent": "lend", "lay": "lie", "spent": "spend", "understood": "understand", "forgave": "forgive", "rose": "rise",
    "burnt": "burn", "mum": "mother", "dad": "father", "knives": "knife", "lives": "life",
}
_STOP = {"to", "be", "a", "an", "the", "of", "in", "on", "at", "something", "someone", "it", "for", "with", "and", "or", "by"}


def _stems(text: str) -> set[str]:
    out: set[str] = set()
    for w in re.findall(r"[a-zà-ÿ]+", text.lower()):
        w = _IRREGULAR.get(w, w)
        out.add(w)
        for end, cuts in (("ing", ("", "e")), ("ed", ("", "e")), ("ies", ("y",)), ("ied", ("y",)), ("es", ("", "e")), ("s", ("",)), ("ly", ("",))):
            if w.endswith(end) and len(w) - len(end) >= 3:
                out.update(w[: -len(end)] + c for c in cuts)
                if end in ("ing", "ed") and w[-len(end) - 1] == w[-len(end) - 2]:
                    out.add(w[: -len(end) - 1])
    return out


@dataclass(frozen=True)
class Use:
    s: Sentence
    form: str
    at: tuple[int, ...]  # which words of the sentence are the item
    own: bool = False  # the sentence was written for this item


class SentencePool:
    def __init__(self, pack: LanguagePack, d: Dictionary, pack_name: str):
        self.pack = pack
        self.d = d
        path = PACKS_DIR / pack_name / "uses.yaml"
        raw = (yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None) or {}
        self.rules: dict[str, dict] = raw.get("items") or {}
        # Sayings mean something else than their words do.
        phrases = [*(raw.get("opaque") or []), *(it.form for it in pack.items.values() if it.kind in ("idiom", "proverb"))]
        self.opaque: dict[str, list[tuple[str, ...]]] = {}  # by first word
        for p in dict.fromkeys(tuple(words_of(x)) for x in phrases):
            self.opaque.setdefault(p[0], []).append(p)
        self.same: dict[str, set[str]] = {}
        for group in raw.get("same") or []:
            for w in group:
                self.same.setdefault(w.lower(), set()).update(x.lower() for x in group if x != w)
        self.names = {w for n in raw.get("names") or [] for w in words_of(n)}
        self.groups: list[list[str]] = [[w.lower() for w in g] for g in raw.get("contrast") or []]
        self._orig: dict[str, list[str]] = {}
        self._forms: dict[str, list[str]] = {}
        self._phrases: dict[str, list[tuple[int, tuple[str, ...]]]] = {}
        self._uses: dict[str, list[Use]] = {}
        self._verbs = {w for w, e in d.entries.items() if "verb" in {p.strip() for p in e.pos.split(",")}}

    # ------------------------------------------------------------------ forms
    def forms(self, it: Item) -> list[str]:
        """The written forms of an item that can be found in a sentence."""
        got = self._forms.get(it.id)
        if got is None:
            got = self._forms[it.id] = self._make_forms(it)
        return got

    def _make_forms(self, it: Item) -> list[str]:
        rule = self.rules.get(it.id) or {}
        if rule.get("forms"):
            return [f.lower() for f in rule["forms"]]
        if it.kind == "pattern" or "+" in it.form:
            return []
        f = it.form.lower().strip(" ?!.")
        if "..." in f:
            return [f.replace("...", " ").strip()] if f.endswith("...") else []
        sep = r"[/,]" if it.kind == "word" else r"/"
        return [" ".join(words_of(p)) for p in re.split(sep, f) if words_of(p)]

    # ------------------------------------------------------------------ uses
    def uses(self, item_id: str) -> list[Use]:
        got = self._uses.get(item_id)
        if got is None:
            got = self._uses[item_id] = self._find(self.pack.items[item_id])
        return got

    def _find(self, it: Item) -> list[Use]:
        rule = self.rules.get(it.id) or {}
        out: list[Use] = []
        seen: set[str] = set()
        for form in self.forms(it):
            ws = words_of(form)
            pool: set[int] | None = None
            for i, w in enumerate(ws):
                ids = set(self.d.sentence_index.get(w, []))
                if i == len(ws) - 1:
                    ids |= set(self.d.sentence_index.get(w + "nan", []))
                pool = ids if pool is None else pool & ids
            for i in sorted(pool or ()):
                s = self.d.sentences[i]
                own = it.id in s.items
                if s.id in seen or (rule.get("only") == "own" and not own):
                    continue
                at = self._positions(it, s, ws, rule)
                if not at or not (own or self._fits(it, form, s, rule)):
                    continue
                seen.add(s.id)
                out.append(Use(s, form, at, own))
        return out

    def _positions(self, it: Item, s: Sentence, ws: list[str], rule: dict) -> tuple[int, ...]:
        origs = self._orig.get(s.id)
        if origs is None:
            origs = self._orig[s.id] = _orig_words(s.pap)[0]
        n = len(ws)
        capital = any(c.isupper() for c in it.form)
        hidden = {i for a, p in self._phrases_in(s) if len(p) > n for i in range(a, a + len(p))} if it.kind == "word" else set()
        out: list[int] = []
        for a in range(len(s.words) - n + 1):
            chunk = s.words[a:a + n]
            if chunk[:-1] != ws[:-1] or chunk[-1] not in (ws[-1], ws[-1] + "nan"):
                continue
            if hidden and not hidden.isdisjoint(range(a, a + n)):
                continue
            if not capital and a > 0 and len(origs) == len(s.words) and origs[a][:1].isupper() and origs[a - 1][:1].isupper():
                continue  # "Tante Mira": a name, not the word mira
            nxt = s.words[a + n] if a + n < len(s.words) else ""
            prv = s.words[a - 1] if a > 0 else ""
            if rule.get("next") and nxt not in rule["next"]:
                continue
            if rule.get("next_not") and nxt in rule["next_not"]:
                continue
            if rule.get("prev_not") and prv in rule["prev_not"]:
                continue
            if rule.get("no_verb_next") and nxt in self._verbs and nxt not in (rule.get("next_ok") or []):
                continue
            out += range(a, a + n)
        return tuple(out)

    def _phrases_in(self, s: Sentence) -> list[tuple[int, tuple[str, ...]]]:
        """The fixed phrases in a sentence and where each one starts."""
        got = self._phrases.get(s.id)
        if got is None:
            got = [(a, p) for a, w in enumerate(s.words) for p in self.opaque.get(w, ()) if tuple(s.words[a:a + len(p)]) == p]
            self._phrases[s.id] = got
        return got

    def _fits(self, it: Item, form: str, s: Sentence, rule: dict) -> bool:
        if rule.get("pap") and not re.search(rule["pap"], s.pap, re.I):
            return False
        if rule.get("not_pap") and re.search(rule["not_pap"], s.pap, re.I):
            return False
        if s.en:
            if rule.get("en") and not re.search(rule["en"], s.en, re.I):
                return False
            if rule.get("not_en") and re.search(rule["not_en"], s.en, re.I):
                return False
        elif rule.get("en"):
            return False
        # The course's own sentences were read through one by one; real ones have to show the meaning.
        return s.authored or not s.en or bool(rule.get("en")) or self.shows(it, form, s.en)

    def shows(self, it: Item, form: str, en: str) -> bool:
        """Does the English of a sentence have a word for this item in it?"""
        want = _stems(re.sub(r"\(.*?\)", "", it.gloss))
        e = self.d.entries.get(form)
        if e:
            for g in e.en:
                want |= _stems(g)
        return bool((want - _STOP or want) & _stems(en))

    # ------------------------------------------------------------------ words that mean the same
    def alike(self, a: str, b: str) -> bool:
        """Two words that could both be right in the same place, so never offered against each other."""
        a, b = a.lower(), b.lower()
        return a == b or b in self.same.get(a, ()) or a in self.same.get(b, ())

    def contrast(self, form: str) -> list[str]:
        """Words a learner could honestly mix this one up with: other days, other colours, other little words."""
        out: list[str] = []
        for g in self.groups:
            if form in g:
                out += [w for w in g if w != form and w not in out and not self.alike(w, form)]
        return out


def load_pool(pack: LanguagePack, d: Dictionary, pack_name: str) -> SentencePool:
    pool = d.__dict__.get("_pool")
    if pool is None:
        pool = d.__dict__["_pool"] = SentencePool(pack, d, pack_name)
    return pool
