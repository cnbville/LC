"""The offline word database: look up, search and read Papiamentu without a model or internet.

Data lives in the language pack (dictionary.tsv, sentences.tsv), built by scripts/build_dictionary.py.
"""

from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .langpack import PACKS_DIR, LanguagePack, _bare

TOKEN = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*|\d+|\s+|[^\w\s]+", re.UNICODE)
WORDLIKE = re.compile(r"[^\W\d_]", re.UNICODE)

SOURCE_LABELS = {
    "course": "course (checked against real text)",
    "gatitos": "Google GATITOS word list",
    "aruba": "Aruban word list, machine translated there",
    "claude": "Claude, unchecked",
}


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

    def brief(self, lang: str = "en") -> str:
        g = {"nl": self.nl, "es": self.es}.get(lang) or self.en
        return "; ".join(g[:3])

    def json(self) -> dict:
        return {
            "word": self.word, "pos": self.pos, "en": self.en, "nl": self.nl, "es": self.es,
            "sources": [SOURCE_LABELS.get(s, s) for s in self.en_source],
            "unchecked": self.en_source == ["claude"],
            "plural_of": self.plural_of, "aruba": self.aruba, "items": self.items, "level": self.level,
            "count": self.count, "frequency": frequency_band(self.count), "official": self.official,
        }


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
            self.entries[r["word"].lower()] = e
        self.by_bare: dict[str, list[str]] = {}
        self.by_loose: dict[str, list[str]] = {}  # also without the tilde, for typing on a plain keyboard
        self.by_aruba: dict[str, str] = {}
        for k, e in self.entries.items():
            self.by_bare.setdefault(_bare(k), []).append(k)
            self.by_loose.setdefault(_loose(k), []).append(k)
            if e.aruba:
                self.by_aruba.setdefault(e.aruba.lower(), k)
        for wrong, right in pack.aruban_to_curacao.items():
            self.by_aruba.setdefault(wrong.lower(), right.lower())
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

    # ------------------------------------------------------------------ lookup
    def resolve(self, word: str) -> tuple[str | None, str]:
        """The headword a written form belongs to, and how it was matched."""
        w = word.lower().replace("’", "'").strip()
        if not w:
            return None, ""
        if w in self.entries:
            return w, "exact"
        if w[-1:] in "áéí" and (w[:-1] + _bare(w[-1])) in self.entries:
            return w[:-1] + _bare(w[-1]), "participle"
        if w in self.by_aruba and self.by_aruba[w] in self.entries:
            return self.by_aruba[w], "aruban"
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
        if key is None:
            return None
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
        elif how == "participle":
            out["note"] = f"{word} is {e.word} with the stress moved to the end (a done action or state)"
        out["examples"] = self.examples((main or e).word, 4)
        out["related"] = self.related((main or e).word)
        return out

    def lookup_brief(self, word: str, lang: str = "en") -> str:
        """A short translation, or nothing."""
        key, _ = self.resolve(word)
        e = self.entries.get(key) if key else None
        if e and e.plural_of:
            e = self.entries.get(e.plural_of, e)
        return e.brief(lang) if e else ""

    def examples(self, word: str, n: int = 4, with_en_first: bool = True) -> list[dict]:
        w = word.lower()
        forms = {w, w + "nan"}
        if w[-1:] in "aei":
            forms.add(w[:-1] + {"a": "á", "e": "é", "i": "í"}[w[-1]])
        if " " in w:
            idx = [i for i, s in enumerate(self.sentences) if re.search(rf"\b{re.escape(w)}\b", s.pap.lower())]
        else:
            idx = sorted({i for f in forms for i in self.sentence_index.get(f, [])})
        sents = [self.sentences[i] for i in idx]
        sents.sort(key=lambda s: (not (with_en_first and s.en), abs(len(s.words) - 11)))
        # Half short course sentences, half real text, so the word is seen both simply and in the wild.
        course = sorted((s for s in sents if s.authored), key=lambda s: abs(len(s.words) - 6))
        real = [s for s in sents if not s.authored]
        mixed = [s for pair in zip(course, real) for s in pair] + course[len(real):] + real[len(course):]
        sents = mixed
        return [{"id": s.id, "pap": s.pap, "en": s.en, "source": s.origin, "authored": s.authored} for s in sents[:n]]

    def related(self, word: str) -> list[dict]:
        """Phrases and course patterns that contain the word."""
        w = word.lower()
        out = []
        for k, e in self.entries.items():
            if " " in k and re.search(rf"(^|\s){re.escape(w)}(\s|$|\?)", k) and e.en:
                out.append({"word": e.word, "en": e.brief()})
            if len(out) >= 8:
                break
        return out

    def search(self, q: str, limit: int = 40) -> list[dict]:
        q = q.strip().lower()
        if not q:
            return []
        hits: dict[str, float] = {}
        key, how = self.resolve(q)
        if key:
            hits[self.entries[key].plural_of or key] = 1e9
        bq = _bare(q)
        for b, keys in self.by_bare.items():
            if b.startswith(bq):
                for k in keys:
                    e = self.entries[k]
                    if e.plural_of:
                        continue
                    hits.setdefault(k, 1e6 + e.count + (5e5 if b == bq else 0))
        words = [w for w in re.findall(r"[a-zà-ÿ]+", q) if w not in _EN_STOP]
        if words:
            sets = [self.en_index.get(w, set()) for w in words]
            for k in set.intersection(*sets) if sets else set():
                e = self.entries[k]
                exact = any(re.sub(r"^to ", "", g.lower()) == q for g in e.en)
                hits.setdefault(k, (2e6 if exact else 0) + e.count + (1e3 if e.items else 0))
        ranked = sorted(hits, key=lambda k: -hits[k])[:limit]
        return [
            {"word": self.entries[k].word, "pos": self.entries[k].pos, "brief": self.entries[k].brief(),
             "level": self.entries[k].level, "frequency": frequency_band(self.entries[k].count),
             "has_en": bool(self.entries[k].en), "unchecked": self.entries[k].en_source == ["claude"]}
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
    def read(self, text: str, known_forms: set[str] | None = None, lang: str = "en") -> list[dict]:
        """Split text into tokens, each word with its headword and a short translation, for tap-to-look-up."""
        known_forms = known_forms or set()
        out = []
        for t in TOKEN.findall(text):
            if not WORDLIKE.match(t):
                out.append({"t": t})
                continue
            key, how = self.resolve(t)
            e = self.entries.get(key) if key else None
            if e and e.plural_of:
                e = self.entries.get(e.plural_of, e)
            tok = {"t": t, "key": e.word if e else None, "brief": e.brief(lang) if e else "", "matched": how}
            if e:
                tok["known"] = e.word.lower() in known_forms
                tok["level"] = e.level
                tok["common"] = e.count >= 300
            if how == "aruban":
                tok["aruban"] = True
            out.append(tok)
        return out


_EN_STOP = {"the", "a", "an", "to", "of", "be", "is", "and", "or", "in", "on", "for", "it", "as", "at", "by", "with", "de", "het", "een", "el", "la", "un", "una", "lo", "los", "las"}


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
