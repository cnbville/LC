"""The writing desk: a short text about the learner's own life, read over offline and kept.

Lessons ask for one sentence at a time. Here the learner says something of their own: what they did
yesterday, who their neighbours are, how to get to their house. A question gets them going, with the
start of a few sentences and, for afterwards, how somebody from the story answered it.

Reading over is done by proof.py and lint.py, sentence by sentence. A grammar slip is not put right
straight away: the desk says where to look and lets the learner have a go first. What the check can't
know is whether a text says what the learner wanted, and the page says so.

A kept text comes back as grammar: "Turn it around" takes the learner's own sentences and asks for them
in the past, about somebody else, as a question. And patterns and words that were used well in a text
count as known in one more place.

The questions are plain text in the pack's writing.txt:

  # home | s3u1 | Unda bo ta biba? | Where do you live?      id, the unit it opens with, the question
  ? Where do you live, and who with?                         what to write about, in English
  > Mi ta biba na … | I live in …                            the start of a sentence
  * ta_present, tin_have                                     patterns that fit it
  @ Mener Eduard | taxi driver                               who answered it, and then their answer,
  Mi ta biba na Otrobanda. | I live in Otrobanda.            one line at a time
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select

from ..db import Learner, LearnerItem, LearnerText, utcnow
from ..dictionary import TOKEN, WORDLIKE, Dictionary, Sentence, words_of
from ..langpack import PACKS_DIR, _bare
from .grammar import NAMES, NEG_WORDS, PRONOUNS, TIME_WORDS
from .lesson import Path as CoursePath
from .lesson import today
from .orders import _TIME, orders
from .profile import USABLE

CREDIT = 0.85  # used in a text of one's own; not a full point, because nobody checks what was meant
XP_BASE, XP_SENTENCE, XP_MOST = 4, 2, 20
TURNS = 3
TURN_TRIES = 2

# What to say about a slip before showing it, and the pattern that explains it.
NUDGE: dict[str, tuple[str, str]] = {
    "ta_bare": ("There's one little word too many here.", "ke_verb"),
    "a_bare": ("This verb makes its past in its own way.", "tin_have"),
    "ta_after": ("Two verbs next to each other: does anything belong between them?", "ke_verb"),
    "no_place": ("Look at where no is standing.", "no_negation"),
    "el_a": ("e or el? It depends on the next word.", "el_a"),
    "number_nan": ("Count the signs that there are several.", "number_no_nan"),
    "loose_nan": ("Look at how you wrote that there are several.", "plural_nan"),
    "adjective": ("Which comes first, the thing or what it's like?", "adj_after_noun"),
    "question": ("After a question word, who or what comes next?", "questions"),
    "doubled": ("Two words here both say when.", "a_past"),
    "between": ("Something is standing between two verbs that belong together.", "bai_verb"),
    "object": ("Where does the person go that it's done to?", "object_after_verb"),
    "accent": ("Look at the last letter: is this the doing, or how something is?", "participle"),
    "accent_word": ("With an accent it's another word. Which of the two do you mean?", ""),
    "ku": ("This word asks a question. Here you need the one that joins.", "relative_ku"),
    "hopi_mas": ("The order of these two.", "hopi_mas"),
    "ndo": ("-ndo can't do it alone.", "gerund_ndo"),
    "dje": ("e doesn't stay e after this little word.", "dje_forms"),
    "glued": ("e doesn't stand alone after a verb.", "verb_e_contraction"),
    "muchu": ("“Too”, or “a lot”? And can it be the last word?", ""),
    "si": ("“If”, or “yes”?", "si_if"),
    "no_marker": ("When does this happen? Nothing in the sentence says so.", "ta_present"),
    "lo_first": ("Who goes before lo, and who after it?", "lo_future"),
    "time": ("The time word and the little word before the verb don't agree.", "lo_future"),
    "nunka": ("nunka at the end needs some company further up.", "nunka_no"),
    "mester_di": ("A thing you need, or something you must do? One little word makes the difference.", "ke_verb"),
    "to_place": ("One little word here belongs to being somewhere, not to going there.", ""),
    "have": ("In Papiamentu this isn't something you are.", "tin_have"),
    "than": ("Compared with what? The word that joins them is another one.", "mas_ku"),
    "better": ("Two words here, and Papiamentu has one of its own for it.", "mas_ku"),
}


# --------------------------------------------------------------------- the questions
@dataclass
class Prompt:
    id: str
    unit: str
    ask: str
    en: str
    help: str = ""
    starts: list[tuple[str, str]] = field(default_factory=list)
    goals: list[str] = field(default_factory=list)
    who: str = ""
    about: str = ""
    lines: list[tuple[str, str]] = field(default_factory=list)


class PromptError(ValueError):
    pass


def parse_prompts(text: str, name: str = "writing") -> list[Prompt]:
    out: list[Prompt] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line, where = raw.strip(), f"{name}:{n}"
        if not line or line.startswith("//"):
            continue
        parts = [p.strip() for p in line[2:].split(" | ")]
        if line.startswith("# "):
            if len(parts) != 4 or not all(parts):
                raise PromptError(f"{where}: expected '# id | unit | question | in English'")
            out.append(Prompt(*parts))
            continue
        if not out:
            raise PromptError(f"{where}: a line before the first question")
        p = out[-1]
        if line.startswith("? "):
            p.help = line[2:].strip()
        elif line.startswith("* "):
            p.goals = [g.strip() for g in line[2:].split(",") if g.strip()]
        elif line.startswith("@ "):
            p.who, p.about = parts[0], parts[1] if len(parts) > 1 else ""
        else:
            start = line.startswith("> ")
            pap, sep, en = (line[2:] if start else line).partition(" | ")
            if not sep or not pap.strip() or not en.strip():
                raise PromptError(f"{where}: expected 'Papiamentu | English', got: {raw!r}")
            (p.starts if start else p.lines).append((pap.strip(), en.strip()))
    return out


@lru_cache(maxsize=4)
def load_prompts(pack_name: str) -> list[Prompt]:
    path: Path = PACKS_DIR / pack_name / "writing.txt"
    return parse_prompts(path.read_text(encoding="utf-8"), path.name) if path.exists() else []


# --------------------------------------------------------------------- sentences and where they stand
@dataclass
class Piece:
    text: str  # one sentence, spaces tidied
    at: list[int]  # where each of its characters stands in what was typed
    ended: bool  # it has its full stop, or a new line after it


_END = re.compile(r"[.!?…]+[\"'”»)]*(?=\s|$)|\n")


def pieces(text: str) -> list[Piece]:
    out, a = [], 0
    for m in [*_END.finditer(text), None]:
        z = m.end() if m else len(text)
        chars: list[str] = []
        at: list[int] = []
        for i in range(a, z):
            c = " " if text[i].isspace() else text[i]
            if c != " " or chars and chars[-1] != " ":
                chars.append(c)
                at.append(i)
        while chars and chars[-1] == " ":
            chars.pop()
            at.pop()
        if any(c.isalpha() for c in chars):
            out.append(Piece("".join(chars), at, bool(m)))
        a = z
    return out


# --------------------------------------------------------------------- the learner's own sentence, turned around
_WORD = r"(?!no\b|ta\b|a\b|lo\b)[^\W\d_]+"
_WHO = r"(?P<subj>" + "|".join(re.escape(n) for n in NAMES) + r"|[Mm]i|[Bb]o|[Ee]l?|[Nn]os|[Bb]oso|[Nn]an)"
_WHOEVER = _WHO[:-1] + rf"|(?:[Mm]i|[Bb]o|[Ss]u|[Nn]os|[Nn]an|[Ee]|[Uu]n) {_WORD}(?: {_WORD})?|[A-ZÀ-Þ][^\W\d_]+)"  # and mi ruman, e kas grandi, Maria
_NOW = re.compile(r"^" + _WHOEVER + r" (?P<no>no )?(?P<m>tabatin|tabata|ta|tin|a|ke|por|mester|gusta)(?P<rest> .+)$")
_LATER = [re.compile(r"^" + a + r" (?P<no>no )?(?P<rest>.+)$") for a in (r"[Ll]o " + _WHO, _WHOEVER + r" lo")]
_SECOND = re.compile(r"(?i)\b(ta|a|lo|tabata|tabatin|tin|ke|por|mester|sa|gusta|si|ora|pasobra|ounke|maske|ma|i|òf|anto)\b|[,;:“”\"]")
_JOINERS = {"despues", "anto", "ma", "i", "pero"}
_KIN = {"muhé", "hòmber", "mayó", "menor"}


@dataclass
class Own:
    """A plain sentence of the learner's: who, no or not, when, what."""
    lead: str  # "Awe", "Despues"; stays where it is
    timed: bool  # the lead is a time word, or there is one further on
    subj: str
    no: bool
    kind: str  # act (ta/a/lo + verb) | be (ta) | have (tin) | bare (ke, por, mester, gusta)
    when: str  # now | past | was | later
    head: str  # the verb of an act, or ke/por/...; "" for be and have
    rest: str  # without the full stop
    mark: str  # . ! or nothing
    vague: bool = False  # ta kuminsá: is starting, or is started; the two don't have the same future

    def say(self, *, subj: str | None = None, no: bool | None = None, when: str | None = None, rest: str | None = None, ask: bool = False) -> str:
        who, no, when = subj or self.subj, self.no if no is None else no, when or self.when
        rest = self.rest if rest is None else rest
        neg = " no" if no else ""
        if self.kind == "bare":
            core = f"{who}{neg} {self.head}"
        else:
            verb = {"act": self.head, "be": "ta", "have": "tin"}[self.kind]
            if when == "later":
                core = f"lo {who}{neg} {verb}" if who in ("mi", "bo") else f"{who} lo{neg} {verb}"
            elif self.kind == "act":
                mark = {"now": "ta", "past": "a", "was": "tabata"}[when]
                core = f"{'el' if who == 'e' and mark == 'a' and not no else who}{neg} {mark} {verb}"
            else:
                core = f"{who}{neg} {verb if when == 'now' else {'ta': 'tabata', 'tin': 'tabatin'}[verb]}"
        s = f"{self.lead} {core}" if self.lead else core
        return s[0].upper() + s[1:] + rest + ("?" if ask else self.mark)


def _subject(who: str, d: Dictionary, names: frozenset[str]) -> str | None:
    """mi, Djuna, mi ruman, e kas grandi: who or what the sentence is about, or None if that can't be told."""
    ws = who.split()
    if who in NAMES:
        return who
    if len(ws) == 1:
        low = who.lower()
        named = low in names or low in d.entries and d.entries[low].pos == "verb"  # Maria; maria is also to get seasick
        return "e" if low == "el" else low if low in PRONOUNS else who if named else None
    pos = lambda w: d.entries[w].pos if w in d.entries else ""
    noun = ws[1].lower()
    if "noun" not in pos(noun) and not (noun.endswith("nan") and "noun" in pos(noun[:-3])):
        return None
    if len(ws) == 3 and not ("adjective" in pos(ws[2].lower()) or ws[2].lower() in _KIN):
        return None
    return who[0].lower() + who[1:]


def own_sentence(text: str, d: Dictionary, names: frozenset[str] = frozenset()) -> Own | None:
    """Read a sentence as one plain clause, or say it isn't one. Nothing is guessed at."""
    m = re.match(r"^(.*?)([.!]?)$", text.strip())
    body, mark = m.group(1), m.group(2)
    if re.search(r"[.!?]", body):
        return None
    ws = body.split()
    low = [w.lower() for w in ws]
    n = next((len(t) for t in _TIME if tuple(low[:len(t)]) == t), 0)
    lead_timed = n > 0
    if not n and low and low[0] in _JOINERS:
        n = 1
    lead, core = " ".join(ws[:n]), " ".join(ws[n:])
    pos = lambda w: {p.strip() for p in (d.entries[w].pos if w in d.entries else "").split(",")}
    m = _NOW.match(core)
    if m:
        mk, rest = m.group("m"), m.group("rest")
        first = re.match(r" ([^\W\d_]+(?:'é)?)", rest)
        act = first and (first.group(1).endswith("'é") or "verb" in pos(first.group(1).lower()) and not ("adjective" in pos(first.group(1).lower()) and mk == "ta"))
        if mk in ("ta", "a", "tabata") and act:
            kind, when, head, rest = "act", {"ta": "now", "a": "past", "tabata": "was"}[mk], first.group(1), rest[first.end():]
            if head.lower() in {"ta", "tin", "ke", "por", "mester", "sa", "no", "lo", "a", "bai", "bini", "bin", "nase", "muri", "keda"} and rest.strip() and \
                    "verb" in pos(words_of(rest)[0] if words_of(rest) else ""):
                return None  # "mi ta bai kumpra ...": two verbs, one idea; leave it alone
            if head.lower() in {"nase", "muri", "sa", "ta", "tin", "por", "mester", "ke"}:
                return None
        elif mk == "a":
            return None
        elif mk in ("ta", "tabata"):
            kind, when, head = "be", "now" if mk == "ta" else "was", ""
        elif mk in ("tin", "tabatin"):
            if rest.strip().lower().startswith("ku "):
                return None
            kind, when, head = "have", "now" if mk == "tin" else "was", ""
        else:
            kind, when, head = "bare", "now", mk
    else:
        m = next((x for x in (rx.match(core) for rx in _LATER) if x), None)
        if not m:
            return None
        head, _, rest = m.group("rest").partition(" ")
        rest = " " + rest if rest else ""
        kind, when = ("be", "later") if head == "ta" else ("have", "later") if head == "tin" else ("act", "later")
        if kind == "act" and "verb" not in pos(head.lower()) or head == "ta" and rest and "verb" in pos(words_of(rest)[0]):
            return None
        head = head if kind == "act" else ""
    if _SECOND.search(rest) or len(rest.split()) > 7:
        return None
    word = pos(words_of(rest)[0]) if kind == "be" and words_of(rest) else set()
    subj = _subject(m.group("subj"), d, names)
    if subj is None:
        return None
    timed = lead_timed or bool(TIME_WORDS & set(words_of(rest))) or any(_tail_of(words_of(rest), t) for t in _TIME)
    return Own(lead, timed, subj, bool(m.group("no")), kind, when, head, rest, mark, {"verb", "adjective"} <= word)


def _tail_of(ws: list[str], t: tuple[str, ...]) -> bool:
    return len(ws) >= len(t) and tuple(ws[-len(t):]) == t


def _about(rest: str, was: str, now: str, d: Dictionary) -> str | None:
    """The rest of the sentence when its person changes: mi ruman -> su ruman. None if it can't be told."""
    toks = TOKEN.findall(rest)
    words = [i for i, t in enumerate(toks) if WORDLIKE.match(t)]
    for k, i in enumerate(words):
        w = toks[i].lower()
        if w in ("ami", "mes", "so", "abo") or w == now == "bo":
            return None
        if w != was:
            continue
        nxt = toks[words[k + 1]].lower() if k + 1 < len(words) else ""
        e = d.entries.get(nxt)
        if not e or "noun" not in e.pos:
            return None
        toks[i] = now
    return "".join(toks)


# --------------------------------------------------------------------- the desk
class Desk:
    def __init__(self, path: CoursePath, pack_name: str = "papiamentu_cw"):
        self.path = path
        self.db, self.d, self.pack = path.db, path.ex.d, path.pack
        self.ex, self.profile = path.ex, path.profile
        self.prompts = load_prompts(pack_name)

    # ------------------------------------------------------------------ the page
    def texts(self, learner: Learner) -> list[LearnerText]:
        return list(self.db.scalars(select(LearnerText).where(LearnerText.learner_id == learner.id).order_by(LearnerText.id.desc())))

    def _questions(self, learner: Learner, texts: list[LearnerText]) -> list[dict]:
        """Every question in the order of the course: whether the learner has got that far, and how often it was answered."""
        times: dict[str, int] = {}
        last: dict[str, str] = {}
        for t in texts:  # newest first
            times[t.prompt] = times.get(t.prompt, 0) + 1
            last.setdefault(t.prompt, t.day)
        units = [u.id for u in self.path.course.units_in_order()]
        cur = self.path.current(learner)
        far = max(1, units.index(self.path.course.nodes[cur].unit)) if cur else len(units)  # the first question is open from the start
        return [{"id": p.id, "ask": p.ask, "en": p.en, "open": (units.index(p.unit) if p.unit in units else 0) <= far,
                 "written": times.get(p.id, 0), "last": last.get(p.id, "")} for p in self.prompts]

    def brief(self, learner: Learner) -> dict:
        """Today's question, for the Learn page."""
        texts = self.texts(learner)
        rows = self._questions(learner, texts)
        q = next((r for r in rows if r["id"] == self._today(rows)), None)
        return {"id": q["id"] if q else "", "ask": q["ask"] if q else "", "en": q["en"] if q else "", "texts": len(texts), "today": sum(1 for t in texts if t.day == today())}

    def home(self, learner: Learner) -> dict:
        texts = self.texts(learner)
        rows = self._questions(learner, texts)
        for r, p in zip(rows, self.prompts, strict=True):
            r.update(help=p.help, starts=[{"pap": a, "en": b} for a, b in p.starts], goals=[self._pattern(g) for g in p.goals if g in self.ex.grammar],
                     example={"who": p.who, "about": p.about, "lines": [{"tokens": self.ex._plain(a), "en": b} for a, b in p.lines]})
        used = {x for t in texts for x in t.patterns or []}
        return {"prompts": rows, "today": self._today(rows), "texts": [self.text_json(t) for t in texts],
                "share": bool((learner.preferences or {}).get("tutor_reads_texts")),
                "stats": {"texts": len(texts), "sentences": sum(t.sentences or 0 for t in texts), "words": sum(t.words or 0 for t in texts),
                          "patterns": len(used), "all_patterns": len(self.ex.grammar)}}

    def _today(self, rows: list[dict]) -> str:
        """The question for today: the newest one that is open and hasn't been answered. After that they come round
        again, the longest ago first, and none twice on one day: yesterday is a different day every time."""
        opened = [r for r in rows if r["open"] and r["last"] != today()]
        fresh = [r for r in opened if not r["written"]]
        return fresh[-1]["id"] if fresh else min(opened, key=lambda r: r["last"])["id"] if opened else ""

    def _pattern(self, item_id: str) -> dict:
        pap, en = self.ex.shows(item_id)
        return {"id": item_id, "title": (self.ex.grammar.get(item_id) or {}).get("title", self.pack.items[item_id].form), "example": pap.replace("*", ""), "en": en}

    def text_json(self, t: LearnerText) -> dict:
        p = next((p for p in self.prompts if p.id == t.prompt), None)
        return {"id": t.id, "prompt": t.prompt, "ask": p.ask if p else "", "en": p.en if p else "", "text": t.text, "sentences": t.sentences or 0,
                "words": t.words or 0, "patterns": len(t.patterns or []), "day": t.day, "xp": t.xp or 0,
                "changed": bool(t.updated_at and t.created_at and (t.updated_at - t.created_at).total_seconds() > 60)}

    # ------------------------------------------------------------------ reading over
    def read(self, learner: Learner, text: str, *, done: bool = False, prompt: str = "") -> dict:
        """What to look at again in a text, and what is in it. Unless the learner says they are done, the word
        being typed and the grammar of an unfinished last sentence are left alone."""
        names = self.ex.names_for(learner)
        ps = pieces(text)
        notes: dict[tuple, dict] = {}
        clean: list[str] = []

        def note(kind: str, said: str, spots: list[tuple[int, int]], **more) -> None:
            n = notes.setdefault((kind, said.lower(), more.get("better", "")), {"kind": kind, "said": said, "at": [], **more})
            n["at"] += [list(x) for x in spots if list(x) not in n["at"]]

        for k, p in enumerate(ps):
            typing = not done and k == len(ps) - 1 and not p.ended
            rep = self.ex.proof.read(p.text, names)
            toks = [m for m in TOKEN.finditer(p.text) if WORDLIKE.match(m.group(0))]
            busy = toks[-1].start() if typing and toks and text and not text[-1].isspace() else -1
            where = lambda w: [(p.at[m.start()], p.at[m.end() - 1] + 1) for m in toks if m.group(0) == w and m.start() != busy]
            for typed, right in dict.fromkeys(rep.accents):
                if spots := where(typed):
                    better = right[0].upper() + right[1:] if typed[:1].isupper() else right
                    note("accent", typed, spots, better=better, text=f"With its accent: {better}.")
            for u in rep.unknown:
                if spots := where(u["word"]):
                    one = type(rep)(p.text, p.text, unknown=[u])
                    note("word", u["word"], spots, suggest=u["suggest"], lang=u["lang"], text=one.unknown_text())
            if not typing and len(rep.fixed) == len(p.text):
                for s in rep.slips:
                    nudge, pattern = NUDGE.get(s.rule, ("Look at this part again.", ""))
                    note("slip", s.said, [(p.at[s.start], p.at[s.end - 1] + 1)], better=s.better, why=s.why, text=nudge,
                         pattern=pattern if pattern in self.ex.grammar else "")
            if rep.clean and not typing:
                clean.append(rep.fixed)
        # m'a and awo are no mistakes, but in a letter they'd be written out: said apart from the notes.
        every, short = self.ex.d.everyday, {}
        for k, p in enumerate(ps):
            if not done and k == len(ps) - 1 and not p.ended:
                continue  # still being typed
            toks = [m for m in TOKEN.finditer(p.text) if WORDLIKE.match(m.group(0))]
            words = words_of(p.text)
            for i, m in enumerate(toks):
                whole = ["no"] if words[i] == "n" else every.parts(words[i], words[i + 1] if i + 1 < len(words) else "")
                if whole and words[i] not in every.in_print and words[i] not in names:
                    end = m.end() + (words[i] == "n")  # the apostrophe of n' goes with it
                    row = short.setdefault(words[i], {"said": "n'" if words[i] == "n" else words[i], "full": " ".join(whole), "at": []})
                    row["at"].append([p.at[m.start()], p.at[end - 1] + 1])
        rows = sorted(notes.values(), key=lambda n: n["at"][0])
        used, items = self.used(clean)
        n_words = sum(len(words_of(p.text)) for p in ps)
        return {"notes": rows, "short": list(short.values()), "sentences": len(ps), "clean": len(clean), "words": n_words,
                "used": [{**self._pattern(i), "times": n} for i, n in used.items() if i in self.ex.grammar],
                "items": len(items), "try": self._try(learner, prompt, used)}

    def used(self, sentences: list[str]) -> tuple[dict[str, int], set[str]]:
        """The course's patterns (and how often) and words in these sentences."""
        bank, pool = self.ex.patterns, self.ex.pool
        found: dict[str, int] = {}
        items: set[str] = set()
        for n, text in enumerate(sentences):
            s = Sentence(id=f"desk:{n}", pap=text, en="", source="learner", words=words_of(text))
            for cache in (bank._orig, pool._orig, pool._phrases):
                cache.pop(s.id, None)
            whole = self.ex.d.everyday.text(text)[0]  # the a of the past is in "M'a kome" too
            also = Sentence(id=f"desk:{n}:full", pap=whole, en="", source="learner", words=words_of(whole)) if whole != text else None
            for i in bank.specs:
                if (bank.meta.get(i) or {}).get("only_asked"):
                    continue  # "nan" is people in general or just they: only the one who wrote it knows
                if i in self.pack.items and (bank.find_own(i, s) or also and bank.find_own(i, also)):
                    found[i] = found.get(i, 0) + 1
            if also:
                bank._orig.pop(also.id, None)
            has = set(s.words) | {w[:-3] for w in s.words if w.endswith("nan")}
            for it in self.pack.items.values():
                if it.kind == "pattern" or it.id in items:
                    continue
                for form in pool.forms(it):
                    ws = words_of(form)
                    if ws and set(ws) <= has and pool._positions(it, s, ws, pool.rules.get(it.id) or {}):
                        items.add(it.id)
                        break
            for cache in (bank._orig, pool._orig, pool._phrases):
                cache.pop(s.id, None)
        return found, items

    def _try(self, learner: Learner, prompt: str, used: dict[str, int]) -> list[dict]:
        """Up to three patterns to bring in: those that fit the question first, then what the learner has met but
        never used in a text, with the shakiest first."""
        p = next((p for p in self.prompts if p.id == prompt), None)
        want = [g for g in (p.goals if p else []) if g in self.ex.grammar and g not in used]
        lis = {li.item_id: li for li in self.profile.all(learner)}
        before = {x for t in self.texts(learner) for x in t.patterns or []}
        rest = sorted((i for i in self.ex.grammar if i in lis and i not in used and i not in want and i not in before), key=lambda i: lis[i].mastery)
        return [self._pattern(i) for i in [*want, *rest][:3]]

    def own_word(self, learner: Learner, word: str) -> None:
        """"It's a name": from now on the desk leaves this word alone."""
        prefs = dict(learner.preferences or {})
        mine = list(prefs.get("own_words", []))
        if word.lower() not in {w.lower() for w in mine}:
            prefs["own_words"] = [*mine, word][-400:]
            learner.preferences = prefs

    # ------------------------------------------------------------------ keeping it
    def keep(self, learner: Learner, text: str, prompt: str = "", t: LearnerText | None = None) -> dict:
        names = self.ex.names_for(learner)
        ps = pieces(text)
        reports = [self.ex.proof.read(p.text, names) for p in ps]
        clean = [r.fixed for r in reports if r.clean]
        used, items = self.used(clean)
        new = t is None
        if t is None:
            t = LearnerText(learner_id=learner.id, prompt=prompt, day=today(), created_at=utcnow(), credited=[], turned={}, xp=0)
            self.db.add(t)
        t.text, t.updated_at = text.strip(), utcnow()
        t.sentences, t.words, t.patterns = len(ps), sum(len(words_of(p.text)) for p in ps), sorted(used)
        if new or t.day == today():
            t.xp = max(t.xp or 0, min(XP_MOST, XP_BASE + XP_SENTENCE * len(clean)) if clean else 0)
        first = [i for i in used if i in self.ex.grammar and not any(i in (o.patterns or []) for o in self.texts(learner) if o is not t)]
        self._credit(learner, t, [*used, *items])
        if new and ps:
            self.profile.update_skill(learner, "writing", {"used_target_correctly": len(clean) >= 0.8 * len(ps)})
        self.db.flush()
        return {"text": self.text_json(t), "first": [self._pattern(i) for i in first], "turns": self.turns(learner, t), "stats": self.path.stats(learner)}

    def _credit(self, learner: Learner, t: LearnerText, ids: list[str]) -> None:
        """What was used well in a text is known in one more place. Only for what the learner has already met,
        once for each text; the next check moves up only for what was due anyway."""
        lis: dict[str, LearnerItem] = {li.item_id: li for li in self.profile.all(learner)}
        now, had = utcnow(), set(t.credited or [])
        for i in dict.fromkeys(ids):
            li = lis.get(i)
            if li is None or i in had or li.mastery < USABLE:
                continue
            due = bool(li.next_due and li.next_due <= now)
            self.profile.record(learner, i, credit=max(CREDIT, li.mastery), context="writing", rungs=0, spacing="short", success=True, advance=due, band=False)
            had.add(i)
        t.credited = sorted(had)

    # ------------------------------------------------------------------ turning it around
    def _turn_list(self, learner: Learner, t: LearnerText) -> list[dict]:
        """The changes to ask for: always the same ones for the same text, each of another kind if it can be."""
        met = {li.item_id for li in self.profile.all(learner)}
        names = self.ex.names_for(learner)
        rng = random.Random(f"{t.id}:{t.text}")
        found: list[dict] = []
        for n, p in enumerate(pieces(t.text)):
            rep = self.ex.proof.read(p.text, names)
            own = own_sentence(rep.fixed, self.d, names) if rep.clean else None
            if own:
                found += [{"key": f"{c['kind']}:{rep.fixed}", "s": n, "source": rep.fixed, **c} for c in self._changes(own) if c["pattern"] in met]
        rng.shuffle(found)
        picks: list[dict] = []
        for fresh in (lambda c: c["kind"] not in {x["kind"] for x in picks} and c["s"] not in {x["s"] for x in picks},
                      lambda c: c["s"] not in {x["s"] for x in picks}, lambda c: c["kind"] not in {x["kind"] for x in picks}):
            for c in found:
                if len(picks) < TURNS and c not in picks and fresh(c):
                    picks.append(c)
        return sorted(picks, key=lambda c: c["s"])

    def _changes(self, o: Own) -> list[dict]:
        out = []
        add = lambda kind, pattern, todo, target: out.append({"kind": kind, "pattern": pattern, "todo": todo, "target": target})
        bound = bool(NEG_WORDS & set(words_of(o.rest)))
        if not bound:
            add("no", "no_negation", "Say that it is so: take the no out." if o.no else "Say that it isn't so.", o.say(no=not o.no))
        if o.kind != "bare" and not o.timed and not bound:
            if o.when == "now":
                if o.kind == "act":
                    add("when", "a_past", "Say that it already happened.", o.say(when="past"))
                add("when", "tabata", "Say that it used to be like that.", o.say(when="was"))
                if not o.vague:
                    add("when", "lo_future", "Say that it's going to be like that." if o.kind != "act" else "Say that it's still to come.", o.say(when="later"))
            elif o.when == "past":
                add("when", "lo_future", "Say that it's still to come.", o.say(when="later"))
                add("when", "ta_present", "Say that it's happening now, or that it always goes like that.", o.say(when="now"))
            else:
                add("when", "ta_present" if o.kind == "act" else "ta_be_adj" if o.kind == "be" else "tin_have", "Say that it is like that now.", o.say(when="now"))
        if o.subj == "mi":
            for who, word in (("e", "su"), ("nos", "nos")):
                rest = _about(o.rest, "mi", word, self.d)
                if rest is not None:
                    add("who", "el_a" if who == "e" and o.when == "past" and not o.no else "pronouns",
                        "Say it about somebody else: he or she." if who == "e" else "Say it about all of us: we.", o.say(subj=who, rest=rest))
            rest = _about(o.rest, "mi", "bo", self.d)
            if rest is not None:
                add("ask", "pronouns", "Ask a friend if the same goes for them.", o.say(subj="bo", rest=rest, ask=True))
        elif o.subj not in PRONOUNS and not o.subj.startswith("un ") and not {"su", "e", "nan"} & set(words_of(o.rest)):
            word = "nan" if words_of(o.subj)[-1].endswith("nan") else "e"
            add("who", "el_a" if word == "e" and o.when == "past" and not o.no else "pronouns", f"Say it again without the words “{o.subj}”.", o.say(subj=word))
        return [c for c in out if c["target"]]

    def turns(self, learner: Learner, t: LearnerText) -> list[dict]:
        state = t.turned or {}
        out = []
        for n, c in enumerate(self._turn_list(learner, t)):
            st = state.get(c["key"]) or {}
            out.append({"n": n, "todo": c["todo"], "tokens": self.ex._plain(c["source"]), "pattern": c["pattern"], "state": st.get("state", ""),
                        "said": st.get("said", ""), "target": c["target"] if st.get("state") else ""})
        return out

    def turn(self, learner: Learner, t: LearnerText, n: int, answer: str) -> dict | None:
        """An answer to one of the changes: right, not yet (with how far it was right), or shown."""
        todo = self._turn_list(learner, t)
        if not 0 <= n < len(todo):
            return None
        c = todo[n]
        turned = dict(t.turned or {})
        st = dict(turned.get(c["key"]) or {"tries": 0})
        want = words_of(c["target"])
        fits = [want, *([w.lower() for w in o] for o in orders(c["target"], re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", c["target"])))]
        got = words_of(answer)
        exact = got in fits
        near = not exact and [_bare(w) for w in got] in [[_bare(w) for w in f] for f in fits]
        if not st.get("state"):
            st["tries"] += 1
            if exact or near or st["tries"] >= TURN_TRIES or not got:
                st.update(state="right" if exact or near else "shown", said=answer.strip())
                li = self.profile.get(learner, c["pattern"], create=False)
                if li:
                    credit = 0.0 if not (exact or near) else 0.8 if st["tries"] == 1 else 0.5
                    self.profile.record(learner, c["pattern"], credit=credit, context="writing", rungs=st["tries"] - 1, spacing="short",
                                        success=credit > 0, advance=False, band=False)
            turned[c["key"]] = st
            t.turned = turned
            self.db.flush()
        out = {"n": n, "state": st.get("state", ""), "target": c["target"] if st.get("state") else ""}
        if out["state"] == "right":
            out["text"] = "Right." if exact else f"Right, apart from an accent: {c['target']}"
        elif out["state"] == "shown":
            out["text"] = f"It's: {c['target']}"
        else:
            k = max(next((i for i, (a, b) in enumerate(zip(got, f)) if a != b), min(len(got), len(f))) for f in fits)
            out["text"] = f"Right as far as “{' '.join(answer.split()[:k])}”. What comes after that?" if 0 < k < len(got) else \
                "It stops too early. What's still missing?" if k == len(got) and got else "Not yet. Start with who, or with when."
        return out
