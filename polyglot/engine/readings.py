"""The library on the Read page: short real texts, and the chapters of the story the learner has been through.

A text (readings.txt) is cut into sentences, each with its English, which stays covered until it's asked for. Every
word can be tapped. Below it are a few questions about what it says, and each question knows the sentence that has
the answer, so a wrong pick sends the learner back to the right place in the text instead of telling them.

How hard a text is depends on the reader: it is the share of its words they have met in the course so far.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from urllib.parse import quote

from ..db import Learner, LessonRun, StudySession, utcnow
from ..dictionary import TOKEN, WORDLIKE, words_of
from ..langpack import PACKS_DIR
from .lesson import Path, today

READ_XP = 8  # for a text read to the end, and one more for each question right at the first go
AGAIN_XP = 3  # for reading it once more
LONGEST = 15 * 60  # seconds: a text left open over lunch doesn't count as an hour of reading
# How much of a text is words they have met. At the end of the course the easiest one here is at 0.8: these are real
# texts, with a lot in them that is said once. With a tap for a word and the English per sentence, two in three is enough.
LEVELS = [(0.72, "easy"), (0.6, "right"), (0.48, "stretch"), (0.0, "later")]

SURE = ("exact", "plural", "done", "glued", "doing", "act", "doer")  # how a word can be found in the dictionary without guessing at its spelling


@dataclass(frozen=True)
class Question:
    at: int  # which sentence has the answer, counted from 0
    ask: str
    right: str
    wrong: tuple[str, ...]


@dataclass
class Reading:
    id: str
    title: str
    title_en: str
    article: str
    topic: str
    paragraphs: list[list[tuple[str, str]]] = field(default_factory=list)  # (Papiamentu, English) for each sentence
    questions: list[Question] = field(default_factory=list)

    @property
    def sentences(self) -> list[tuple[str, str]]:
        return [s for p in self.paragraphs for s in p]

    @property
    def url(self) -> str:
        return "https://pap.wikipedia.org/wiki/" + quote(self.article.replace(" ", "_"))


def parse_readings(text: str, where: str = "readings.txt") -> list[Reading]:
    """See the head of readings.txt for the format."""
    out: list[Reading] = []
    fresh = True
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if m := re.match(r"# ([a-z0-9-]+) \| ", line):
            parts = [p.strip() for p in line[2:].split(" | ")]
            if len(parts) != 5:
                raise ValueError(f"{where}:{n}: a text starts with id | title | title in English | article | topic")
            out.append(Reading(*parts))
            fresh = True
        elif not line:
            fresh = True
        elif line.startswith("#"):
            continue
        elif not out:
            raise ValueError(f"{where}:{n}: a sentence before the first text")
        elif line.startswith("?"):
            m = re.match(r"\? (\d+) \| (.+?) = (.+)$", line)
            options = [o.strip() for o in m.group(3).split(" / ")] if m else []
            if len(options) < 3 or not 1 <= int(m.group(1)) <= len(out[-1].sentences):
                raise ValueError(f"{where}:{n}: a question is '? sentence | question = right / wrong / wrong'")
            out[-1].questions.append(Question(int(m.group(1)) - 1, m.group(2), options[0], tuple(options[1:])))
        else:
            parts = line.split(" | ")
            if len(parts) != 2:
                raise ValueError(f"{where}:{n}: a sentence is 'Papiamentu | English'")
            if fresh:
                out[-1].paragraphs.append([])
                fresh = False
            out[-1].paragraphs[-1].append((parts[0].strip(), parts[1].strip()))
    return out


@lru_cache(maxsize=4)
def load_readings(pack_name: str) -> list[Reading]:
    path = PACKS_DIR / pack_name / "readings.txt"
    return parse_readings(path.read_text(encoding="utf-8"), path.name) if path.exists() else []


class Library:
    _words: dict[str, list[set[str]]] = {}  # for each text, the forms of every word in it: the same for every learner
    _ease: dict[str, float] = {}  # and how much of it somebody can read who has met the whole course

    def __init__(self, path: Path, pack_name: str):
        self.path, self.db, self.d = path, path.db, path.ex.d
        self.readings = load_readings(pack_name)

    def reading(self, rid: str) -> Reading | None:
        return next((r for r in self.readings if r.id == rid), None)

    # ------------------------------------------------------------------ how much of it can they read?
    def _met(self, learner: Learner) -> set[str]:
        """The forms of every word and pattern the learner has come across."""
        out: set[str] = set()
        for li in self.path.profile.all(learner):
            if li.item_id in self.path.pack.items:
                out.update(self.path._item_words(li.item_id))
        return out

    def _forms(self, w: str) -> set[str]:
        """The written form, and the words it's a plural or another form of: whoever has met kas can read kasnan."""
        key, _ = self.d.resolve(w)
        e = self.d.entries.get(key) if key else None
        return {w} | ({e.word.lower(), e.plural_of.lower(), e.form_of.lower()} - {""} if e else set())

    def _names(self, text: str) -> set[str]:
        """Words that are somebody or somewhere: a capital letter that isn't the start of a sentence, or on no list.
        With what stands inside a name (Pieter de Meij, Ring of Fire), and a letter that is only a letter."""
        out, start = set(), True
        tokens = TOKEN.findall(text)
        words = [t for t in tokens if WORDLIKE.match(t)]
        i = -1
        for t in tokens:
            if WORDLIKE.match(t):
                i += 1
                found = self.d.resolve(t)[1] in SURE
                shouted = len(t) > 2 and t.isupper() and found  # a line in capitals
                if t[:1].isupper() and not shouted and not (start and self.d.resolve(t)[0]):
                    out.add(t.lower())
                elif not found and (len(t) == 1 or words[i + 1:i + 2] and words[i + 1][:1].isupper()):
                    out.add(t.lower())
                start = False
            elif re.search(r"[.!?:\n]", t):  # each line of a song starts with a capital
                start = True
        return out

    def names(self, r: Reading) -> set[str]:
        return {n for pap, _ in r.sentences for n in self._names(pap)}

    def share(self, r: Reading, met: set[str]) -> float:
        """How much of the text is made of words they have met. Names and numbers don't count."""
        if r.id not in self._words:
            names = self.names(r)
            self._words[r.id] = [self._forms(w) for pap, _ in r.sentences for w in words_of(pap) if w not in names and not w.isdigit()]
        words = self._words[r.id]
        return sum(1 for forms in words if forms & met) / max(1, len(words))

    def ease(self, r: Reading) -> float:
        """Which text is easier when nothing has been met yet, or as much in both."""
        if not self._ease:
            everything = {w for i in self.path.course.item_unit for w in self.path._item_words(i)}
            self._ease.update({x.id: self.share(x, everything) for x in self.readings})
        return self._ease[r.id]

    # ------------------------------------------------------------------ the shelf
    def _read(self, learner: Learner) -> dict[str, LessonRun]:
        """The best go at each text that was read to the end."""
        out: dict[str, LessonRun] = {}
        for run in self.path._runs(learner):
            if run.kind == "read" and run.finished_at:
                rid = run.node_id.split(":", 1)[1]
                if rid not in out or run.xp > out[rid].xp:
                    out[rid] = run
        return out

    def shelf(self, learner: Learner) -> dict:
        met, read = self._met(learner), self._read(learner)
        texts = []
        for r in self.readings:
            share = self.share(r, met)
            done = read.get(r.id)
            texts.append({"id": r.id, "title": r.title, "en": r.title_en, "topic": r.topic, "sentences": len(r.sentences),
                          "words": sum(len(words_of(p)) for p, _ in r.sentences), "share": round(share, 2),
                          "level": next(name for least, name in LEVELS if share >= least),
                          "done": {"day": done.day, "right": sum(1 for x in done.results if x["success"]), "of": len(done.results)} if done else None})
        texts.sort(key=lambda t: (bool(t["done"]), -t["share"], -self.ease(self.reading(t["id"]))))
        first = self.reading(texts[0]["id"]) if texts and not texts[0]["done"] else None
        return {"texts": texts, "topics": sorted({r.topic for r in self.readings}), "chapters": self.chapters(learner),
                "story_total": len(self.path.play.story.scenes),
                "opening": dict(zip(("pap", "en"), first.sentences[0])) if first else None}

    def suggestion(self, learner: Learner) -> dict | None:
        """For the Learn page: a text they haven't read, as soon as there is one with enough words they have met."""
        t = next(iter(self.shelf(learner)["texts"]), None)
        return {k: t[k] for k in ("id", "title", "en", "share")} if t and not t["done"] and t["level"] in ("easy", "right") else None

    # ------------------------------------------------------------------ one text
    def open(self, learner: Learner, r: Reading) -> dict:
        met, names = self._met(learner), self.names(r)
        paragraphs = [[{"tokens": self._tokens(pap, met, names, learner.support_language or "en"), "en": en} for pap, en in p] for p in r.paragraphs]
        rng = random.Random(r.id)
        questions = []
        for q in r.questions:
            options = [q.right, *q.wrong]
            rng.shuffle(options)
            questions.append({"ask": q.ask, "options": options})
        done = self._read(learner).get(r.id)
        return {"id": r.id, "title": r.title, "en": r.title_en, "topic": r.topic, "share": round(self.share(r, met), 2),
                "paragraphs": paragraphs, "questions": questions, "done": done.day if done else None,
                "source": {"title": r.article, "url": r.url, "site": "Papiamentu Wikipedia", "licence": "CC BY-SA 4.0",
                           "licence_url": "https://creativecommons.org/licenses/by-sa/4.0/"}}

    def own(self, learner: Learner, text: str) -> list[dict]:
        """A text of the learner's own, marked the same way."""
        return self._tokens(text, self._met(learner), self._names(text), learner.support_language or "en")

    def _tokens(self, pap: str, met: set[str], names: set[str], lang: str) -> list[dict]:
        out = []
        for t in self.d.read(pap, lang):
            low = t["t"].lower().replace("’", "'")
            if low in names and not (t.get("brief") and t["matched"] in SURE):  # Santa Ana isn't aña
                t = {"t": t["t"], "name": True}
            elif t.get("key"):  # Kòrsou is in the dictionary, but nobody has to learn it
                t["known"] = t["t"][:1].isupper() and low in names or bool(self._forms(low) & met)
            out.append(t)
        return out

    def check(self, r: Reading, n: int, option: str) -> dict:
        """One pick. A wrong one gets the place in the text to look at again, not the answer."""
        q = r.questions[n]
        return {"right": option.strip() == q.right, "at": q.at}

    def finish(self, learner: Learner, r: Reading, picks: list[str], seconds: int = 0) -> dict:
        """Read to the end: `picks` are the learner's first answers, `seconds` is how long the text was open."""
        results = [{"type": "read", "mode": "read", "success": pick.strip() == q.right} for q, pick in zip(r.questions, picks)]
        right = sum(1 for x in results if x["success"])
        before = self._read(learner).get(r.id)
        now = utcnow()
        began = now - timedelta(seconds=min(max(0, seconds), LONGEST))
        ss = StudySession(learner_id=learner.id, mode="path", started_at=began, ended_at=now)
        self.db.add(ss)
        self.db.flush()
        run = LessonRun(learner_id=learner.id, session_id=ss.id, node_id=f"read:{r.id}", kind="read", queue=[], pos=0, episode_ids=[],
                        results=results, xp=AGAIN_XP if before else READ_XP + right, started_at=began, finished_at=now, day=today())
        self.db.add(run)
        self.db.flush()
        rest = [t for t in self.shelf(learner)["texts"] if not t["done"]]
        return {"xp": run.xp, "right": right, "of": len(results), "again": bool(before), "next": rest[0] if rest else None}

    # ------------------------------------------------------------------ the story so far
    def chapters(self, learner: Learner) -> list[dict]:
        story = self.path.play.story
        played = {run.node_id for run in self.path._runs(learner) if run.kind == "story" and run.finished_at}
        return [{"unit": s.unit, "n": story.place(s.unit)[0], "chat": s.chat, "label": story.label(s.unit), "title": s.title, "en": s.title_en} for s in story.scenes if f"{s.unit}.story" in played]

    def chapter(self, learner: Learner, unit: str) -> dict | None:
        """A scene as it reads when it's done, with the lines the learner said in it."""
        story = self.path.play.story
        run = next((x for x in reversed(self.path._runs(learner)) if x.kind == "story" and x.finished_at and x.node_id == f"{unit}.story"), None)
        if run is None:
            return None
        s = story.scene(unit)
        met, lang = self._met(learner), learner.support_language or "en"
        names = self.path.play.names | self.path.ex.names_for(learner)
        rows = []
        for row in self.path.play.transcript(s, met, run.results):
            if not row.get("note"):
                here = [t.get("help") for t in row["tokens"]]  # "awor ei" is two words that mean one thing in this scene
                text = "".join(t["t"] for t in row["tokens"])
                row["tokens"] = self._tokens(text, met, names | self._names(text), lang)
                for t, h in zip(row["tokens"], here):
                    if h and h in s.glosses.values():
                        t["here"] = h
            rows.append(row)
        done = self.chapters(learner)
        after = done[[c["unit"] for c in done].index(unit) + 1:]
        return {"unit": unit, "label": story.label(unit), "chat": s.chat, "title": s.title, "en": s.title_en, "story": story.title, "lines": rows, "next": after[0] if after else None}
