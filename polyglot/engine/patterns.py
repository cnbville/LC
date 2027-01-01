"""Find grammar patterns (a + verb, tabata + verb, ounke ...) in real sentences, without a model.

A pattern item in the course ("tabata + verb") has no single word to look for, so the offline
lessons could not use it. Each pattern now has one or more small specs in the pack's
patterns.yaml, written as a row of tokens:

  word         that word (lower case); alternatives with |, e.g.  bai|bini, also mixed with the classes below: ta|a|V
  V N A        a verb, noun or adjective, going by the dictionary's part of speech
  AJ           an adjective that is not also a verb (grandi, kansá; not ofresé)
  P            a participle: a verb with the stress moved to the end (skirbí, hasí), or í for e (konosí, sorprendí, kohí)
  S            a subject: mi bo e el nos boso nan, or a capitalised name
  W            the last word of any subject: as S, or a noun (mi mama), a plural, or aki/ei after a thing
  #            a number word or digits
  ##           a number made of two words (trintisinku)
  PL           a plural noun (ends in -nan)
  NDO          a verb in -ndo (trahando, komiendo)
  'E           a verb with é glued on (bis'é, dun'é)
  -dó          a person word made from a verb (trahadó, piskadónan)
  -mente       a word made with that ending (normalmente)
  T'           ta glued on (t'asina, t'ami)
  =            the same word as the one before it (chikí chikí)
  *            any one word
  ~            up to five words, as few as possible
  ^ / $        start / end of the sentence

A token in [brackets] is the pattern's key: it is marked in the sentence, and a fill-in exercise
blanks it. Matching runs on the sentence's words, so punctuation never gets in the way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..dictionary import Dictionary, Sentence
from ..langpack import PACKS_DIR, _bare, read_yaml
from ..number_words import COMPOUND, NUMBERS

SUBJECTS = {"mi", "bo", "e", "el", "nos", "boso", "nan", "ami", "abo", "m"}
MARKERS = {"ta", "a", "lo", "tabata"}  # they say when; a verb comes after them
POINTING = {"aki", "ei", "aya", "akinan", "einan", "ayanan", "esaki", "esei", "tur", "hende"}
GAP = 5


@dataclass
class Tok:
    kind: str  # lit | V | N | A | P | S | W | # | ## | PL | NDO | E | T | DO | MENTE | = | * | ~ | ^ | $
    words: frozenset[str] = frozenset()
    key: bool = False
    classes: frozenset[str] = frozenset()  # for a mix of words and classes: ta|a|V


@dataclass
class Match:
    start: int  # word index
    end: int  # exclusive
    keys: list[int]  # word indices of the key tokens


_CLASSES = {"V": "V", "N": "N", "A": "A", "AJ": "AJ", "P": "P", "S": "S", "W": "W", "#": "#", "PL": "PL", "NDO": "NDO", "'E": "E"}


def _pos_set(pos: str) -> set[str]:
    return {p.strip() for p in pos.split(",")}


def parse(spec: str) -> list[Tok]:
    out = []
    for raw in spec.split():
        key = raw.startswith("[") and raw.endswith("]")
        t = raw.strip("[]")
        kind = {"V": "V", "N": "N", "A": "A", "AJ": "AJ", "P": "P", "S": "S", "W": "W", "#": "#", "##": "##", "PL": "PL", "NDO": "NDO", "'E": "E",
                "T'": "T", "-dó": "DO", "-mente": "MENTE", "=": "=", "*": "*", "~": "~", "^": "^", "$": "$"}.get(t)
        if kind:
            out.append(Tok(kind, key=key))
        elif "|" in t and any(p in _CLASSES for p in t.split("|")):
            parts = t.split("|")
            out.append(Tok("alt", frozenset(p.lower() for p in parts if p not in _CLASSES), key, frozenset(_CLASSES[p] for p in parts if p in _CLASSES)))
        else:
            out.append(Tok("lit", frozenset(w.lower() for w in t.split("|")), key=key))
    return out


class PatternBank:
    """Pattern items -> real sentences that show them, with the span to mark."""

    def __init__(self, d: Dictionary, specs: dict[str, dict]):
        self.d = d
        self.specs = {k: [parse(s) for s in v.get("find", [])] for k, v in specs.items()}
        self.own = {k: [parse(s) for s in v["own"]] for k, v in specs.items() if v.get("own")}
        self.meta = specs
        self._cache: dict[str, list[tuple[Sentence, Match]]] = {}
        self._orig: dict[str, tuple] = {}
        self._verbs = {w for w, e in d.entries.items() if "verb" in _pos_set(e.pos)} - MARKERS

    # ------------------------------------------------------------------ word classes
    def _pos(self, w: str, want: str) -> bool:
        e = self.d.entries.get(w)
        if e is None and w.endswith("nan") and len(w) > 5:
            e = self.d.entries.get(w[:-3])
        return bool(e and want in _pos_set(e.pos))

    def _is(self, tok: Tok, w: str, prev: str | None, orig: str) -> bool:
        k = tok.kind
        if k == "lit":
            return w in tok.words
        if k == "alt":
            return w in tok.words or any(self._is(Tok(c), w, prev, orig) for c in tok.classes)
        if k == "*":
            return True
        if k == "V":
            return w in self._verbs or w not in MARKERS and self._pos(w, "verb")
        if k == "N":
            return self._pos(w, "noun")
        if k == "A":
            return self._pos(w, "adjective")
        if k == "AJ":
            return self._pos(w, "adjective") and w not in self._verbs
        if k == "P":
            if len(w) < 4 or w[-1] not in "áéíó":
                return False
            if w in self._verbs:  # kushiná, kontestá: the plain verb already ends that way, so only what stands before it tells
                return prev in ("wòrdu", "ser")
            return any(b in self._verbs for b in ([w[:-1] + _bare(w[-1])] + ([w[:-1] + e for e in "éèe"] if w[-1] == "í" else [])))
        if k == "S":
            return w in SUBJECTS or (orig[:1].isupper() and w not in self.d.entries)
        if k == "W":
            return w in SUBJECTS or w in POINTING or orig[:1].isupper() or self._pos(w, "noun") or self._is(Tok("PL"), w, prev, orig)
        if k == "#":
            return w in NUMBERS or w.isdigit()
        if k == "##":
            return w in COMPOUND
        if k == "PL":
            return w.endswith("nan") and len(w) > 5 and w not in ("tambenan",) and (self._pos(w[:-3], "noun") or w[:-3] in self.d.entries)
        if k == "NDO":
            return w.endswith("ndo") and len(w) > 5
        if k == "E":
            return bool(re.fullmatch(r"[^\W\d_]+'é", w))
        if k == "T":
            return w.startswith("t'") and len(w) > 2
        if k == "DO":
            return self.verb_of_doer(w) is not None
        if k == "MENTE":
            return w.endswith("mente") and len(w) > 7
        if k == "=":
            return prev is not None and w == prev
        return False

    def verb_of_doer(self, w: str) -> str | None:
        """trahadó -> traha, organisadónan -> organisá. None for rondó and the like, where no verb is left."""
        w = w.removesuffix("nan")
        if not w.endswith("dó") or len(w) < 5:
            return None
        stem = w[:-2]
        accent = {"a": "á", "e": "é", "i": "í"}
        return next((v for v in (stem, stem[:-1] + accent.get(stem[-1], stem[-1])) if v in self._verbs), None)

    # ------------------------------------------------------------------ matching
    def match(self, words: list[str], origs: list[str], toks: list[Tok]) -> Match | None:
        anchored = bool(toks) and toks[0].kind == "^"
        body = toks[1:] if anchored else toks
        starts = [0] if anchored else range(len(words))
        for s in starts:
            m = self._from(words, origs, body, s, s, [])
            if m:
                return m
        return None

    def _from(self, words, origs, toks, i, start, keys) -> Match | None:
        if not toks:
            return Match(start, i, keys)
        t, rest = toks[0], toks[1:]
        if t.kind == "$":
            return Match(start, i, keys) if i == len(words) else None
        if t.kind == "~":
            for j in range(i, min(len(words), i + GAP) + 1):
                m = self._from(words, origs, rest, j, start, keys)
                if m:
                    return m
            return None
        if i >= len(words):
            return None
        prev = words[i - 1] if i > 0 else None
        if i > 0 and origs[i][:1].isupper() and (t.kind in ("V", "N", "A", "AJ", "P") or t.kind == "alt" and not t.classes & {"S", "W"}):
            return None  # a name in the middle of a sentence (Mira, Rudy) is not a verb
        if not self._is(t, words[i], prev, origs[i]):
            return None
        return self._from(words, origs, rest, i + 1, start, keys + ([i] if t.key else []))

    def _words(self, s: Sentence):
        got = self._orig.get(s.id)
        if got is None:
            got = self._orig[s.id] = _orig_words(s.pap)
        return got

    def _candidates(self, item_id: str) -> list[Sentence]:
        """Only sentences that contain one of each spec's rarest literal words need a closer look."""
        idx: set[int] = set()
        for toks in self.specs.get(item_id, []):
            lits = [t.words for t in toks if t.kind == "lit"]
            if not lits:
                return self.d.sentences
            rarest = min(lits, key=lambda ws: sum(len(self.d.sentence_index.get(w, [])) for w in ws))
            for w in rarest:
                idx.update(self.d.sentence_index.get(w, []))
        return [self.d.sentences[i] for i in sorted(idx)]

    def find_own(self, item_id: str, s: Sentence) -> Match | None:
        """The pattern in a sentence the learner wrote. People don't write like exercises: "Mi mama a bebe kòfi"
        shows a + verb just as well as "Mi a bebe kòfi", so the wider specs count here too."""
        m = self.find(item_id, s)
        if m or item_id not in self.own:
            return m
        origs, breaks, commas = self._words(s)
        if len(origs) != len(s.words):
            return None
        meta = self.meta.get(item_id) or {}
        if meta.get("unless") and self.find_own(meta["unless"], s):
            return None
        leave, not_after = set(meta.get("own_not", [])), set(meta.get("not_after", []))
        bounds = [0] + sorted(b for b in breaks if 0 < b < len(origs)) + [len(origs)]
        for toks in self.own[item_id]:
            for a, b in zip(bounds, bounds[1:]):
                m = self.match(s.words[a:b], origs[a:b], toks)
                if not m or not m.keys:
                    continue
                m = Match(m.start + a, m.end + a, [k + a for k in m.keys])
                if leave & set(s.words[m.start:m.end]) or m.start > 0 and s.words[m.start - 1] in not_after:
                    continue
                if meta.get("comma_before_key") and m.keys[0] - 1 not in commas:
                    continue
                if meta.get("commas") is False and any(m.start <= i < m.end - 1 for i in commas):
                    continue
                return m
        return None

    def find(self, item_id: str, s: Sentence) -> Match | None:
        origs, breaks, commas = self._words(s)
        if len(origs) != len(s.words):
            return None
        meta = self.meta.get(item_id) or {}
        not_after = set(meta.get("not_after", []))
        exclude = set(meta.get("exclude", []))
        if meta.get("unless") and self.find(meta["unless"], s):  # another pattern explains the sentence better
            return None
        # A pattern never runs across the end of a sentence (. ? ! ; :), so "^" is the start of each part.
        bounds = [0] + sorted(b for b in breaks if 0 < b < len(origs)) + [len(origs)]
        for toks in self.specs.get(item_id, []):
            for a, b in zip(bounds, bounds[1:]):
                m = self.match(s.words[a:b], origs[a:b], toks)
                if not m or not m.keys:
                    continue
                m = Match(m.start + a, m.end + a, [k + a for k in m.keys])
                if m.start > 0 and s.words[m.start - 1] in not_after:
                    continue
                if exclude & set(s.words[m.start:m.end]):
                    continue
                if meta.get("comma_after_key") is False and m.keys[0] in commas:
                    continue
                if meta.get("comma_before_key") and m.keys[0] - 1 not in commas:  # "..., no ta asina?", not "E no ta asina."
                    continue
                if meta.get("commas") is False and any(m.start <= i < m.end - 1 for i in commas):
                    continue
                return m
        return None

    def sentences_for(self, item_id: str) -> list[tuple[Sentence, Match]]:
        if item_id not in self._cache:
            out = []
            if item_id in self.specs:
                for s in self._candidates(item_id):
                    m = self.find(item_id, s)
                    if m:
                        out.append((s, m))
            self._cache[item_id] = out
        return self._cache[item_id]

    def has(self, item_id: str) -> bool:
        if item_id in self._cache:
            return bool(self._cache[item_id])
        return item_id in self.specs and any(self.find(item_id, s) for s in self._candidates(item_id))

    def note(self, item_id: str) -> str:
        return (self.meta.get(item_id) or {}).get("note", "")

    def key_words(self, item_id: str) -> set[str]:
        """Every literal key word in the item's specs: the pool for fill-in options."""
        out: set[str] = set()
        for toks in self.specs.get(item_id, []):
            for t in toks:
                if t.key and t.kind == "lit":
                    out |= set(t.words)
        return out


def _orig_words(text: str) -> tuple[list[str], set[int]]:
    """The words as written, the word indices that start a new sentence part, and words followed by a comma."""
    from ..dictionary import TOKEN, WORDLIKE

    words, breaks, commas = [], set(), set()
    for t in TOKEN.findall(text):
        if WORDLIKE.match(t):
            words.append(t.replace("’", "'"))
        elif re.search(r"[.?!;:]", t) and not re.fullmatch(r"'+", t):
            breaks.add(len(words))
        elif "," in t and words:
            commas.add(len(words) - 1)
    return words, breaks, commas


def load_patterns(d: Dictionary, pack_name: str) -> PatternBank:
    bank = d.__dict__.get("_patterns")
    if bank is None:
        bank = PatternBank(d, read_yaml(PACKS_DIR / pack_name / "patterns.yaml").get("patterns", {}))
        d.__dict__["_patterns"] = bank
    return bank
