"""The offline word database: look up, search and read Papiamentu without a model or internet.

Data lives in the language pack (dictionary.tsv, sentences.tsv), built by scripts/build_dictionary.py.
"""

from __future__ import annotations

import csv
import hashlib
import math
import re
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path

from . import english
from .everyday import read_everyday
from .langpack import PACKS_DIR, LanguagePack, _bare

TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*|\d+|\s+|[^\w\s]+", re.UNICODE)
WORDLIKE = re.compile(r"[^\W\d_]", re.UNICODE)

SOURCE_LABELS = {
    "course": "course (checked against real text)",
    "gatitos": "Google GATITOS word list",
    "aruba": "Aruban word list, machine translated there",
    "claude": "Claude, unchecked",
    "form": "worked out from the verb",
}
_FORMS = ["done", "glued", "doing", "act", "doer"]  # the order they're listed in
_ACCENT = {"a": "á", "e": "é", "i": "í"}
_NOT_A_FORM = {"awá", "mafiá", "mashá", "firmamentu", "temperamentu", "partidó"}  # end like one of a verb's forms and aren't one


@dataclass
class Entry:
    word: str
    pos: str = ""
    en: list[str] = field(default_factory=list)
    en_source: list[str] = field(default_factory=list)
    nl: list[str] = field(default_factory=list)
    es: list[str] = field(default_factory=list)
    plural_of: str = ""
    aruba: str = ""
    items: list[str] = field(default_factory=list)
    level: int | None = None
    count: int = 0
    official: bool = False
    form_of: str = ""  # the verb this is a form of: kumprá, kumpr'é and kumprando are all kumpra
    form: str = ""  # done, glued, doing, act or doer

    def brief(self, lang: str = "en") -> str:
        g = {"nl": self.nl, "es": self.es}.get(lang) or self.en
        return "; ".join(g[:3])

    def json(self) -> dict:
        return {
            "word": self.word, "pos": self.pos, "en": self.en, "nl": self.nl, "es": self.es,
            "sources": [SOURCE_LABELS.get(s, s) for s in self.en_source],
            "unchecked": self.en_source == ["claude"],
            "plural_of": self.plural_of, "aruba": self.aruba, "items": self.items, "level": self.level,
            "count": self.count, "official": self.official,
            "frequency": frequency_band(self.count) if self.count or " " not in self.word else "",  # phrases aren't counted
            "form_of": self.form_of, "form": self.form,
        }


# What the little words mean when one of them is half of a short form: k'otro, with another.
_LITTLE = {"ta": "is", "pa": "for", "ku": "with", "na": "to", "di": "of", "un": "a", "e": "the", "no": "not", "a": "(did)", "mi": "I", "bo": "you", "nan": "they", "nos": "we"}
_PARTICLES = {"for", "up", "down", "out", "off", "away", "back", "after"}
_SHORT = [(r"\bcan't\b|\bcannot\b", "can not"), (r"\bwon't\b", "will not"), (r"n't\b", " not"), (r"\blet's\b", "let us"), (r"'m\b", " am"), (r"'re\b", " are"),
          (r"'ll\b", " will"), (r"'ve\b", " have"), (r"\b(it|he|she|that|there|here|what|who|where|how|when)'s\b", r"\1 is")]


_SAME = {"ill": "sick", "mum": "mother", "mom": "mother", "dad": "father", "kid": "child", "kids": "children", "grandma": "grandmother", "grandpa": "grandfather",
         "store": "shop", "movie": "film", "hi": "hello", "hey": "hello", "pretty": "beautiful", "okay": "ok"}


def _said(en: str) -> tuple[str, ...]:
    """The words of an English phrase, spelled out: "I'm fine!" and "I am fine" are the same thing."""
    s = re.sub(r"\(.*?\)", " ", en.lower().replace("’", "'"))
    for a, b in _SHORT:
        s = re.sub(a, b, s)
    return tuple(_SAME.get(w, w) for w in re.findall(r"[a-z0-9]+(?:'[a-z]+)?", s))


def _plain(said: tuple[str, ...]) -> tuple[str, ...]:
    """Without the little word in front: "to come back", "the day before yesterday"."""
    return said[1:] if len(said) > 1 and said[0] in ("to", "the", "a", "an") else said


_COMMA = re.compile(r",\s*(?![^()]*\))")  # "know (a fact, how to)" is one meaning


def _once(glosses: list[str]) -> list[str]:
    """The lists repeat each other ("eat", "to eat"). Each sense once, the way it's put first."""
    seen, out = set(), []
    for g in glosses:
        senses = {re.sub(r"^to |\s*\(.*?\)", "", p.strip().lower()) for p in _COMMA.split(g)}
        if not senses <= seen:
            out.append(g)
        seen |= senses
    return out


def _glosses(e: Entry) -> list[str]:
    """The English of an entry in separate words, bare: "to close, shut (a door)" is close and shut."""
    return [re.sub(r"^to |\s*\(.*?\)", "", p.strip()) for g in e.en for p in _COMMA.split(g.lower())]


def _dutch_spanish(e: Entry) -> set[str]:
    """Its Dutch and Spanish, bare: "het huis" is huis."""
    return {re.sub(r"^(de|het|een|el|la|un|una) |\s*\(.*?\)", "", p.strip()) for g in e.nl + e.es for p in re.split(r"[,;/]", g.lower())}


def frequency_band(n: int) -> str:
    if n >= 2000:
        return "very common"
    if n >= 300:
        return "common"
    if n >= 40:
        return "less common"
    if n > 0:
        return "rare"
    return "not seen in the texts"


@dataclass
class Sentence:
    id: str
    pap: str
    en: str
    source: str
    words: list[str]  # lower-case tokens
    level: int | None = None  # set for the course's own graded sentences
    authored: bool = False  # written for the course (by Claude), not found in real text
    items: tuple[str, ...] = ()  # course items the sentence was written to show
    alt: tuple[str, ...] = ()  # other word orders that are just as right

    @property
    def origin(self) -> str:
        return COURSE_SOURCE if self.authored else self.source


COURSE_SOURCE = "Written for the course by Claude; not yet checked by a native speaker"


def read_course_sentences(*paths: Path, levels: dict[str, int] | None = None) -> list[Sentence]:
    """The course's own sentences, one per line: "Papiamentu | English", or with a third part for other
    word orders that are just as right: "Papiamentu | English | other order".

    Headers say what follows: "## level 3" (graded sentences, course_sentences.txt) or "## item_id"
    (sentences written to show that item, item_sentences.txt). A sentence in both files is kept once,
    with every item it was written for.
    """
    found: dict[str, Sentence] = {}
    levels = levels or {}
    for path in paths:
        if not path.exists():
            continue
        level, item = 1, ""
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"##\s*(?:level\s+(\d+)|([\w']+))\s*$", line)
            if m:
                item = m.group(2) or ""
                level = int(m.group(1)) if m.group(1) else levels.get(item, 1)
                continue
            if not line.strip() or line.startswith("#") or " | " not in line:
                continue
            pap, en, *alt = (p.strip() for p in line.split(" | "))
            key = pap.lower()
            s = found.get(key)
            if s is None:
                sid = "c-" + hashlib.sha1(pap.encode("utf-8")).hexdigest()[:8]
                s = found[key] = Sentence(sid, pap, en, "course", words_of(pap), level=level, authored=True)
            if item and item not in s.items:
                s.items += (item,)
            s.alt += tuple(a for a in alt if a and a not in s.alt)
    return list(found.values())


def _rows(path: Path):
    if not path.exists():
        return []
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if not ln.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t"))


def apostrophes(text: str) -> str:
    """mir´é and mir`é as mir'é: on many keyboards those two are easier to reach. Every letter keeps its place."""
    return re.sub(r"(?<=[^\W\d_])[´`ʼ′‘‛]", "'", text)


def words_of(text: str) -> list[str]:
    return [t.lower().replace("’", "'") for t in TOKEN.findall(text) if WORDLIKE.match(t)]


class Dictionary:
    def __init__(self, pack: LanguagePack, pack_name: str):
        self.pack = pack
        base = PACKS_DIR / pack_name
        self.entries: dict[str, Entry] = {}
        for r in _rows(base / "dictionary.tsv"):
            e = Entry(
                word=r["word"], pos=r["pos"], en=_split(r["en"]), en_source=[s for s in r["en_source"].split(",") if s],
                nl=_split(r["nl"]), es=_split(r["es"]), plural_of=r["plural_of"], aruba=r["aruba"],
                items=[s for s in r["items"].split(",") if s], level=int(r["level"]) if r["level"] else None,
                count=int(r["count"] or 0), official=r["official"] == "yes",
            )
            e.en = _once(e.en)
            self.entries[r["word"].lower()] = e
        self.everyday = replace(read_everyday(pack_name), known=lambda w: self.entries[w].count + 1 if w in self.entries else 0)
        self.english_verbs = english.VERBS | {m.group(1) for e in self.entries.values() for g in e.en if (m := re.match(r"to ([a-z]+)", g))}
        self.family: dict[str, list[Entry]] = {}  # kumpra: kumprá, kumpr'é, kumprando, kumpramentu, kumpradó
        for e in self.entries.values():
            self._add_form(e)
            if e.form_of:
                self.family.setdefault(e.form_of.lower(), []).append(e)
        self.by_bare: dict[str, list[str]] = {}
        self.by_loose: dict[str, list[str]] = {}  # also without the tilde, for typing on a plain keyboard
        self.by_aruba: dict[str, str] = {wrong.lower(): right.lower() for wrong, right in pack.aruban_to_curacao.items()}
        for k, e in self.entries.items():
            self.by_bare.setdefault(_bare(k), []).append(k)
            self.by_loose.setdefault(_loose(k), []).append(k)
        for k, e in sorted(self.entries.items(), key=lambda x: -x[1].count):  # two words with one Aruban form: the common one
            if e.aruba and e.aruba.lower() not in self.entries:
                self.by_aruba.setdefault(e.aruba.lower(), k)
        self.sentences = [
            Sentence(r["id"], r["pap"], r["en"], r["source"], words_of(r["pap"])) for r in _rows(base / "sentences.tsv")
        ] + read_course_sentences(base / "course_sentences.txt", base / "item_sentences.txt",
                                  levels={i.id: i.difficulty for i in pack.items.values()})
        self.sentence_by_id = {s.id: s for s in self.sentences}
        self.sentence_index: dict[str, list[int]] = {}
        for i, s in enumerate(self.sentences):
            for w in set(s.words):
                self.sentence_index.setdefault(w, []).append(i)
        # English word -> entries whose translation contains it, for searching from English.
        self.en_index: dict[str, set[str]] = {}
        for k, e in self.entries.items():
            for g in e.en + e.nl + e.es:
                for w in re.findall(r"[a-zà-ÿ]+", g.lower()):
                    if len(w) > 1 and w not in _EN_STOP:
                        self.en_index.setdefault(w, set()).add(k)
        # What people say in more than one word: "how are you" is kon ta bai?, "let's go" is ban.
        self.sayings: dict[tuple[str, ...], list[str]] = {}
        for k, e in self.entries.items():
            for g in e.en if "form" not in e.en_source else ():
                for p in re.split(r"[;/,]", g):
                    if len(said := _plain(_said(p))) > 1:
                        self.sayings.setdefault(said, []).append(k)
        self.said = [_said(s.en) for s in self.sentences]
        self.spoken = [tuple(s.words) for s in self.sentences]
        self.said_index: dict[str, set[int]] = {}
        for i, ws in enumerate(self.said):
            for w in ws:
                self.said_index.setdefault(w, set()).add(i)

    # ------------------------------------------------------------------ forms of a verb
    def _verb_behind(self, w: str) -> tuple[str, str] | None:
        """The verb a word is made from, and how: kumprá (done), kumpr'é (glued to it), kumprando (doing), kumpramentu (act), kumpradó (doer)."""
        if w in _NOT_A_FORM:
            return None
        if w.endswith("'é"):
            stems, how = [w[:-2] + v for v in "aeiáéíou"], "glued"
            if w.endswith("gu'é"):  # laga + e is written lagu'é, to keep the sound of the g
                stems += [w[:-3] + "a", w[:-3] + "á"]
        elif w.endswith("ié"):
            stems, how = [w[:-1], w[:-2] + "í"], "glued"
        elif w.endswith("ando"):
            stems, how = [w[:-4] + "a", w[:-4] + "á"], "doing"
        elif w.endswith("iendo"):
            stems, how = [w[:-5] + v for v in "ieíé"], "doing"
        elif w.endswith("mentu"):
            stems, how = [w[:-5], w[:-6] + _ACCENT.get(w[-6:-5], "")], "act"
        elif w.endswith("dó"):
            stems, how = [w[:-2], w[:-3] + _ACCENT.get(w[-3:-2], "")], "doer"
        elif w[-1:] in "áéí":
            stems, how = [w[:-1] + _bare(w[-1])], "done"
            if w[-1] == "í":  # konosé, konosí; pèrdè, pèrdí; kohe, kohí
                stems += [w[:-1] + e for e in "éèe"]
        else:
            return None
        verb = next((s for s in stems if s != w and (e := self.entries.get(s)) and "verb" in e.pos.split(", ")), None)
        return (verb, how) if verb else None

    def done_form(self, verb: str) -> str | None:
        """kushina -> kushiná, skirbi -> skirbí, bende -> bendí, konosé -> konosí; None if the word lists don't have it."""
        v = verb.lower()
        ends = {"a": "á", "i": "í", "e": "íé", "é": "í", "è": "í"}.get(v[-1:], "")
        return next((w for x in ends if (w := v[:-1] + x) in self.entries), None)

    def plain_of_done(self, word: str) -> str | None:
        """kushiná -> kushina, bendí -> bende."""
        found = self._verb_behind(word.lower())
        return found[0] if found and found[1] == "done" else None

    def verb_gloss(self, verb: str) -> str:
        """The verb in English without its to: buy, look for. Empty if the lists only have a noun for it."""
        for g in sorted(self.entries[verb].en, key=lambda g: not g.startswith("to ")) if "noun" in self.entries[verb].pos else self.entries[verb].en:
            g = re.split(r"[;,(/]", re.sub(r"^to ", "", g.lower()))[0].strip()
            if g and g.split()[0] in self.english_verbs:
                return g
        return ""

    def _add_form(self, e: Entry) -> None:
        """The word lists give kumprá the same translation as kumpra, or none. Say what the form means."""
        found = self._verb_behind(e.word.lower())
        if " " in e.word or e.plural_of or not found or e.pos in ("noun", "adverb") and found[1] not in ("act", "doer"):
            return
        verb, how = found
        same = set(e.en) <= {*self.entries[verb].en, *("to " + g for g in self.entries[verb].en)} or all(g.startswith("to ") for g in e.en)
        e.form_of, e.form = self.entries[verb].word, how
        gloss = self.verb_gloss(verb)
        if how == "done" and any(not g.startswith("to ") for g in e.en):  # kansá: tired, and not also "to tire"
            e.en = [g for g in e.en if not g.startswith("to ")]
        if gloss and same and not e.items:
            e.en = [self._form_en(gloss, how)]
            e.en_source, e.nl, e.es = ["form"], [], []

    @staticmethod
    def _form_en(gloss: str, how: str) -> str:
        """The verb's translation in the shape of the form: sell, done -> sold."""
        return {"done": re.sub(r"^been ", "", english.done(gloss)), "doing": english.doing(gloss), "act": english.doing(gloss),
                "doer": "someone who " + english.does(gloss), "glued": english.with_object(gloss, "it / him / her")}[how]

    def _form_note(self, word: str, verb: str, how: str) -> str:
        g = self.verb_gloss(verb.lower())
        of = f"{verb} ({g})" if g else verb
        how_done = "the end turns into í" if verb[-1:] in "éè" or word[-1:] == "í" and verb[-1:] == "e" else "the stress moves to the end"
        return {"done": f"{word} is the done-form of {of}: {how_done}.",
                "glued": f"{word} is {of} with e (it, him, her) melted onto it.",
                "doing": f"{word} is {of} + ndo: right in the middle of it.",
                "act": f"{word} is {of} + mentu: the doing of it, as a thing you can talk about.",
                "doer": f"{word} is {of} + dó: the one who does it."}[how]

    # ------------------------------------------------------------------ lookup
    def resolve(self, word: str) -> tuple[str | None, str]:
        """The headword a written form belongs to, and how it was matched."""
        w = word.lower().replace("’", "'").strip()
        if not w:
            return None, ""
        if w == "n":  # mi n' sa: the apostrophe isn't read as part of the word
            w = "n'"
        if w in self.entries:
            return w, "exact"
        if found := self._verb_behind(w):
            return found
        if w in self.by_aruba and self.by_aruba[w] in self.entries:
            return self.by_aruba[w], "aruban"
        if w.endswith("nan") and len(w) > 5 and w[:-3] in self.entries:  # paisnan is pais, not paísnan
            return w[:-3], "plural"
        cands = self.by_bare.get(_bare(w), []) or self.by_loose.get(_loose(w), [])
        if cands:
            return max(cands, key=lambda k: self.entries[k].count), "accents"
        if w.endswith("nan") and len(w) > 5:
            key, how = self.resolve(w[:-3])
            if key:
                return key, "plural"
        return None, ""

    def lookup(self, word: str) -> dict | None:
        key, how = self.resolve(word)
        if key is None or how == "accents" and self.everyday.parts(word):  # p'e is pa e, and not p'é
            return self._short(word)
        e = self.entries[key]
        main = self.entries.get(e.plural_of) if e.plural_of else None
        out = (main or e).json()
        out["matched"] = how
        out["asked"] = word
        if main:
            out["note"] = f"{e.word} is the plural of {main.word}"
        elif how == "plural":
            out["note"] = f"{word} is the plural of {e.word}"
        elif how == "aruban":
            out["note"] = f"{word} is the Aruban spelling; on Curaçao it's {e.word}"
        elif how == "accents":
            out["note"] = f"Written with accents: {e.word}"
        elif how == "exact" and (whole := self.everyday.parts(word)) and f"({' '.join(whole)})" not in "; ".join(e.en):
            out["note"] = self._short_note(word, whole)
        elif how in ("done", "glued", "doing", "act", "doer"):
            out["note"] = self._form_note(word.lower(), e.word, how)
        elif e.form_of:
            out["note"] = self._form_note(e.word, e.form_of, e.form)
        out["examples"] = self.examples((main or e).word, 4) or (self.examples(e.form_of, 4) if e.form_of else [])
        out["related"] = self.related((main or e).word)
        out["rule"] = self.rule_of(main or e)
        verb = (e.form_of or e.word).lower()
        out["family"] = [{"word": x.word, "en": x.brief(), "form": x.form} for x in sorted(self.family.get(verb, []), key=lambda x: _FORMS.index(x.form)) if x is not e and x.en]
        return out

    def _short_note(self, word: str, whole: list[str]) -> str:
        e = self.entries.get(word.lower())
        ordinary = "'" not in word and e is not None and len(e.en) > 1  # paso is also a step
        return f"{word} {'can be' if ordinary else 'is'} short for {' '.join(whole)}."

    def _short(self, word: str) -> dict | None:
        """A short form that has no entry of its own: p'otro is pa otro, for another."""
        whole = self.everyday.parts(word)
        if not whole:
            return None
        e = Entry(word=word.lower().replace("’", "'"), pos="", en=[self._short_en(word, whole)])
        return e.json() | {"matched": "short", "asked": word, "note": self._short_note(word, whole), "examples": self.examples(" ".join(whole), 4),
                           "related": [], "rule": None, "family": []}

    def _short_en(self, word: str, whole: list[str]) -> str:
        """Its English: from the list, or the first meaning of each word it stands for."""
        first = lambda w: re.split(r"[;,(]", _LITTLE.get(w) or self.lookup_brief(w))[0].strip()
        return self.everyday.meaning(word) or " ".join(x for w in whole if (x := first(w)))

    def lookup_brief(self, word: str, lang: str = "en") -> str:
        """A short translation, or nothing."""
        key, how = self.resolve(word)
        if (key is None or how == "accents") and lang == "en" and (whole := self.everyday.parts(word)):
            return self._short_en(word, whole)
        return self._brief(key, how, lang) if key else ""

    def _brief(self, key: str, how: str, lang: str = "en") -> str:
        """What the word means as it stands there: skirbié is "write it", kartanan "letters"."""
        e = self.entries[key]
        main = self.entries.get(e.plural_of, e) if e.plural_of else e
        if lang == "en" and how in _FORMS and (gloss := self.verb_gloss(key)):
            return self._form_en(gloss, how)
        if lang == "en" and (main is not e or how == "plural") and "noun" in main.pos:
            senses = main.en[:3] if main.pos == "noun" else main.en[:1]  # mayor is also "older"
            return "; ".join(dict.fromkeys(", ".join(dict.fromkeys(english.plural(g).split(", "))) for g in senses))
        return main.brief(lang)

    def examples(self, word: str, n: int = 4, with_en_first: bool = True) -> list[dict]:
        w = word.lower().strip("?!. ")
        forms = {w, w + "nan"}
        if w[-1:] in "aei":
            forms.add(w[:-1] + {"a": "á", "e": "é", "i": "í"}[w[-1]])
        if " " in w:
            idx = [i for i, s in enumerate(self.sentences) if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", s.pap.lower())]
        else:
            idx = sorted({i for f in forms for i in self.sentence_index.get(f, [])})
        sents = [self.sentences[i] for i in idx]
        sents.sort(key=lambda s: (not (with_en_first and s.en), abs(len(s.words) - 11)))
        # Half course sentences, half real text, so the word is seen both simply and in the wild. Of the course's own,
        # the ones written to show this word come first, then the easiest. "Por fabor" says little about por, "can".
        shows = set(self.entries[w].items) if w in self.entries else set()
        phrases = re.compile("|".join(rf"\b{re.escape(k)}\b" for k in self.entries if " " in k and "+" not in k and w in k.split()) or r"(?!)")
        course = sorted((s for s in sents if s.authored), key=lambda s: (
            shows.isdisjoint(s.items), bool(phrases.search(s.pap.lower())), s.level or 10, abs(len(s.words) - 6)))
        real = [s for s in sents if not s.authored]
        mixed = [s for pair in zip(course, real) for s in pair] + course[len(real):] + real[len(course):]
        sents = mixed
        return [{"id": s.id, "pap": s.pap, "en": s.en, "source": s.origin, "authored": s.authored} for s in sents[:n]]

    def say(self, q: str, n: int = 4) -> list[dict]:
        """Whole sentences for a question of two words or more: "I'm hungry" gives Mi tin hamber, and "bai kas" gives
        sentences with that in them, the shortest first. When none has it, the ones most like it, marked near."""
        def show(found: list[int], near: bool = False) -> list[dict]:
            return [{"pap": (s := self.sentences[i]).pap, "en": s.en, "source": s.origin, "authored": s.authored, "near": near} for i in found[:n]]

        fits = lambda i: self.sentences[i].en and len(self.said[i]) < 18
        for ws, said, index in ((_said(q), self.said, self.said_index), (tuple(words_of(q)), self.spoken, self.sentence_index)):
            if len(ws) > 1 and (found := set.intersection(*(set(index.get(w, ())) for w in ws))):
                found = [i for i in found if fits(i) and any(said[i][k:k + len(ws)] == ws for k in range(len(said[i]) - len(ws) + 1))]
                if found:
                    return show(sorted(found, key=lambda i: (len(said[i]), not self.sentences[i].authored, self.sentences[i].level or 10, i)))
        names = {w.lower() for w in re.findall(r"(?<=\s)[A-Z][a-z]+", q)}
        for ws in (set(_said(q)), set(_said(q)) - names):  # "I live in Berlin": nobody does here, but others live somewhere
            weight = {w: math.log(len(self.said) / len(self.said_index[w])) for w in ws if w in self.said_index}
            if len(ws) < 3 or len(weight) < len(ws):  # a word no sentence has: the rest would say something else
                continue
            score = {i: sum(weight[w] for w in ws & set(self.said[i])) / sum(weight.values()) - 0.03 * abs(len(self.said[i]) - len(ws))
                     for i in set().union(*(self.said_index[w] for w in ws)) if fits(i)}
            if best := sorted((i for i, x in score.items() if x >= 0.6), key=lambda i: (-score[i], not self.sentences[i].authored, self.sentences[i].level or 10, i)):
                return show(best, near=True)
        return []

    def rule_of(self, e: Entry) -> str | None:
        """The course pattern an entry stands for: "lo + verb" is grammar, not a word."""
        return next((i for i in e.items if self.pack.items[i].kind == "pattern"), None)

    def related(self, word: str) -> list[dict]:
        """Phrases and course patterns that contain the word."""
        w = word.lower()
        out = []
        for k, e in self.entries.items():
            if " " in k and k != w and re.search(rf"(^|\s){re.escape(w)}(\s|$|\?)", k) and e.en:
                out.append({"word": e.word, "en": e.brief(), "rule": self.rule_of(e)})
            if len(out) >= 8:
                break
        return out

    def search(self, q: str, limit: int = 40) -> list[dict]:
        """Words for q, which may be Papiamentu or English. The word itself comes first, unless it only looks like one the
        course teaches for that English word: "come" is how Aruba writes kome, but who types it wants bini."""
        q = apostrophes(q).replace("’", "'").strip().lower()
        if not q:
            return []
        hits: dict[str, float] = {}

        def hit(k: str, score: float) -> None:
            hits[k] = max(score, hits.get(k, 0))

        def taught(k: str, q: str) -> bool:
            """A word of the course with this meaning: its first one before a second one, an early word before a late one."""
            e = self.entries[k]
            if not e.items or " " in k or k in self.everyday.short and k != "bin" or q not in (glosses := _glosses(e)):  # awor before awo
                return False
            plainly = q in (re.sub(r"^to ", "", p.strip()) for g in e.en for p in _COMMA.split(g.lower()))  # not "keep (a promise)"
            hit(k, 5e8 + 1e7 * ((glosses[0] == q) + 2 * plainly) - 1e5 * (e.level or 10) + min(e.count, 9e4))
            return True

        key, how = self.resolve(q)
        if not key and " " in q:  # "kon ta bai" is in here as kon ta bai?
            key, how = next(((k, "exact") for k in (q.rstrip("?!. ") + end for end in ("", "?", "!")) if k in self.entries), (None, ""))
        if not key:
            q = re.sub(r"^(to|the|an?|my|your) (?=[a-z])", "", q)  # "to be", "the house"
        in_course = False
        bq = _bare(q)
        for b, keys in self.by_bare.items():
            if b.startswith(bq):
                for k in keys:
                    e = self.entries[k]
                    if e.plural_of:
                        continue
                    hit(k, 1e6 + e.count + (5e5 if b == bq else 0))
        words = [w for w in re.findall(r"[a-zà-ÿ]+", q) if w not in _EN_STOP]
        base = english.bases(frozenset(self.english_verbs))  # "went" finds bai, "bought" kumpra
        if words:
            plain = " ".join(base.get(w, w) for w in q.split())
            sets = [self.en_index.get(w, set()) | self.en_index.get(base.get(w, w), set()) for w in words]
            for k in set.intersection(*sets) if sets else set():
                e = self.entries[k]
                glosses = _glosses(e)
                if "form" in e.en_source:
                    exact = 0
                else:
                    exact = 1.3 if q in glosses[:1] else 1.25 if q in glosses else 1.1 if q in _dutch_spanish(e) else plain in glosses and not e.form_of
                hit(k, 2e6 * exact + e.count + (1e3 if e.items else 0))
                in_course |= bool(exact) and taught(k, q)
        elif q in _EN_STOP:  # "I", "the", "not": too common to index, but the course has them
            in_course = any([taught(k, q) for k in self.entries])
        for k in self.sayings.get(_plain(_said(q)), []) if not key else []:
            hit(k, 8e8 + (1e7 if self.entries[k].items else 0) + self.entries[k].count)
        if " " in q and not key and max(hits.values(), default=0) < 2e6:  # nothing means just this: is it a sentence?
            parts = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?", q)[:8]
            known = [self.resolve(w)[1] == "exact" for w in parts]
            in_english = sum(w in _EN_STOP or w in self.en_index for w in _said(q)) > sum(known)
            if not hits or all(known) or in_english and len(parts) > 2:  # what each of its words gives
                if in_english:  # here "I" is mi, not i (and); "I'm cooking" is made with kushina
                    said = [w for w in _said(q)[:9] if w not in ("do", "does", "did")]
                    said = [base.get(w, w) if w.endswith("ing") or i and said[i - 1] in ("he", "she", "it") and w not in ("is", "was") else w for i, w in enumerate(said)]  # she lives
                    for i in range(len(said) - 1, 0, -1):  # "look for" is one thing: buska
                        if said[i] in _PARTICLES and (base.get(said[i - 1], said[i - 1]), said[i]) in self.sayings:
                            said[i - 1:i + 1] = [base.get(said[i - 1], said[i - 1]) + " " + said[i]]
                    each = [[r for r in self.search(w, limit=4) if r["word"].lower() != w and {w, base.get(w, w)} & set(_glosses(self.entries[r["word"].lower()]))][:2]
                            for w in said]
                else:
                    each = [self.search(w, limit=1 if k else 3) for w, k in zip(parts, known)]
                return list({r["word"]: r for rows in zip_longest(*each) for r in rows if r}.values())[:limit]
        if key:
            key = self.entries[key].plural_of or key
            hit(key, 1e9 if how == "exact" and self.entries[key].items or not in_course else 4e8)
        ranked = sorted(hits, key=lambda k: -hits[k])[:limit]
        return [
            {"word": self.entries[k].word, "pos": self.entries[k].pos, "brief": self.entries[k].brief(),
             "level": self.entries[k].level, "frequency": frequency_band(self.entries[k].count),
             "has_en": bool(self.entries[k].en), "unchecked": self.entries[k].en_source == ["claude"], "rule": self.rule_of(self.entries[k])}
            for k in ranked
        ]

    def browse(self, letter: str = "", only_translated: bool = True, offset: int = 0, limit: int = 100, sort: str = "az") -> dict:
        rows = [e for k, e in self.entries.items() if not e.plural_of and (e.en or not only_translated)]
        if letter:
            rows = [e for e in rows if _bare(e.word.lower()).startswith(letter.lower())]
        if sort == "common":
            rows.sort(key=lambda e: -e.count)
        else:
            rows.sort(key=lambda e: _bare(e.word.lower()))
        return {
            "total": len(rows),
            "rows": [{"word": e.word, "pos": e.pos, "brief": e.brief(), "level": e.level, "frequency": frequency_band(e.count),
                      "unchecked": e.en_source == ["claude"]} for e in rows[offset: offset + limit]],
        }

    def stats(self) -> dict:
        main = [e for e in self.entries.values() if not e.plural_of]
        return {
            "entries": len(self.entries), "headwords": len(main), "translated": sum(1 for e in main if e.en),
            "sentences": len(self.sentences), "with_english": sum(1 for s in self.sentences if s.en),
            "unchecked": sum(1 for e in main if e.en_source == ["claude"]),
        }

    # ------------------------------------------------------------------ reading
    def read(self, text: str, lang: str = "en") -> list[dict]:
        """Split text into tokens, each word with its headword and a short translation, for tap-to-look-up."""
        out = []
        for t in TOKEN.findall(text):
            if not WORDLIKE.match(t):
                out.append({"t": t})
                continue
            key, how = self.resolve(t)
            brief = self._brief(key, how, lang) if key else self.lookup_brief(t, lang)  # p'otro: a short form without an entry
            e = self.entries.get(key) if key else None
            if e and e.plural_of:
                e = self.entries.get(e.plural_of, e)
            tok = {"t": t, "key": e.word if e else None, "brief": brief, "matched": how}
            if e:
                tok["level"] = e.level
                tok["common"] = e.count >= 300
            if how == "aruban":
                tok["aruban"] = True
            out.append(tok)
        return out


_EN_STOP = {"i", "the", "a", "an", "to", "of", "be", "is", "am", "are", "and", "or", "in", "on", "for", "it", "as", "at", "by", "with", "de", "het", "een", "el", "la", "un", "una", "lo", "los", "las"}


def _loose(w: str) -> str:
    return _bare(w).replace("ñ", "n").replace("ü", "u")


def _split(s: str) -> list[str]:
    return [p.strip() for p in s.split(";") if p.strip()] if s else []


@lru_cache(maxsize=4)
def _cached(pack_name: str) -> Dictionary:
    from .langpack import load_pack

    return Dictionary(load_pack(pack_name), pack_name)


def load_dictionary(pack_name: str) -> Dictionary:
    return _cached(pack_name)
