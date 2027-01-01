"""The story: one short scene per unit, read line by line, in which the learner takes part. Offline.

Lessons teach words and patterns one sentence at a time. A scene puts them together: people talk to
each other, something happens, and the learner has to follow it, work out a new word from what is
going on, and say something that fits. The scenes make one long story, so there is a reason to go on.

The scenes are plain text in the pack's story.txt, one step per line:

  % Un aña na Otrobanda | A year ...       the title of the whole story
  & Tante Mira = You rent a room ...       who somebody is; in brackets, & (Bisiña), for a word that isn't a name

  # s1u1 | Na porta | At the door          a scene: the unit it belongs to, its title in both languages
  @ It is early. You knock.                what is going on, in English
  * Ta mainta. | It is morning.            the same, told in Papiamentu
  Tante Mira: Bon dia! | Good morning!     someone says something
  ? Is she angry? = No / Yes               a question about what was said: the right answer comes first
  ~ bon dia = good morning / goodbye       what does this word from the last lines mean here?
  > Bon dia! | Good morning!               a reply that fits (there may be more than one) ...
  x Ayó! | Bye! | You've only just come.   ... and replies that don't, each with the reason why
  + Say you're fine. | Mi ta bon.          put the words in order to say this (more right orders after a |)
  ! What do you want? | ke | Mi ke kòfi. | I want coffee.
                                           the learner's own words, which must use (one of) these words;
                                           then an example of an answer that works
  = shon = sir, madam                      the meaning to show for a word here, when the dictionary's won't do

Words the course has not taught by that unit can be tapped for their meaning; the tests keep them few.

Some units have a chat instead (chats.txt, the same format): messages from the same people on the learner's phone,
in the short forms people really use (m'a, mi'n, p'abo). Scenes and chats are numbered apart.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ..langpack import PACKS_DIR, read_yaml

YOU = "You"


@dataclass
class Option:
    text: str  # Papiamentu for a reply, English for a question
    right: bool
    en: str = ""
    why: str = ""


@dataclass
class Step:
    kind: str  # note | tell | line | ask | guess | reply | build | own
    who: str = ""
    pap: str = ""
    en: str = ""
    prompt: str = ""
    options: list[Option] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    alt: list[str] = field(default_factory=list)


@dataclass
class Scene:
    unit: str
    title: str
    title_en: str
    steps: list[Step] = field(default_factory=list)
    glosses: dict[str, str] = field(default_factory=dict)
    chat: bool = False  # messages on the phone, not a scene of the story

    @property
    def speakers(self) -> list[str]:
        return list(dict.fromkeys(s.who for s in self.steps if s.kind == "line"))

    def papiamentu(self) -> list[str]:
        """Every Papiamentu text in the scene, wrong replies included: for the spelling and vocabulary checks."""
        out = [self.title]
        for s in self.steps:
            if s.pap:
                out.append(s.pap)
            out += s.alt
            if s.kind == "reply":
                out += [o.text for o in s.options]
        return out

    def transcript(self) -> list[dict]:
        """The scene as it reads when it is done: every line, with the learner's part filled in."""
        out = []
        for s in self.steps:
            if s.kind in ("line", "tell"):
                out.append({"who": s.who, "pap": s.pap, "en": s.en})
            elif s.kind == "note":
                out.append({"who": "", "pap": "", "en": s.en})
            elif s.kind == "reply":
                o = next(o for o in s.options if o.right)
                out.append({"who": YOU, "pap": o.text, "en": o.en})
            elif s.kind in ("build", "own"):
                out.append({"who": YOU, "pap": s.pap, "en": s.en})
        return out


@dataclass
class Story:
    title: str = ""
    title_en: str = ""
    cast: dict[str, str] = field(default_factory=dict)  # who somebody is
    names: set[str] = field(default_factory=set)  # the words of the cast that are names, lower case
    scenes: list[Scene] = field(default_factory=list)

    def scene(self, unit: str) -> Scene | None:
        return next((s for s in self.scenes if s.unit == unit), None)

    def place(self, unit: str) -> tuple[int, int]:
        """Which scene it is and how many there are; a chat is counted among the chats."""
        sc = self.scene(unit)
        alike = [s.unit for s in self.scenes if sc and s.chat == sc.chat]
        return (alike.index(unit) + 1, len(alike)) if sc else (0, 0)

    def label(self, unit: str) -> str:
        sc = self.scene(unit)
        return f"{'Chat' if sc and sc.chat else 'Scene'} {self.place(unit)[0]}"


ACTS = ("ask", "guess", "reply", "build", "own")  # the steps the learner does something in


class StoryError(ValueError):
    pass


def _parts(text: str, n: int, where: str) -> list[str]:
    got = [p.strip() for p in text.split(" | ")]
    if len(got) < n or not all(got[:n]):
        raise StoryError(f"{where}: expected {n} parts separated by ' | ', got: {text!r}")
    return got


def _choices(text: str, where: str) -> tuple[str, list[Option]]:
    head, sep, tail = text.partition(" = ")
    opts = [o.strip() for o in tail.split(" / ") if o.strip()]
    if not sep or len(opts) < 2:
        raise StoryError(f"{where}: expected 'question = right / wrong', got: {text!r}")
    return head.strip(), [Option(o, i == 0) for i, o in enumerate(opts)]


def _said_in(prompt: str) -> str:
    """The English of a line to build, from its prompt: what is between the quotes, or else the brackets."""
    for pat in (r"“([^”]+)”", r"\"([^\"]+)\"", r"\(([^)]+)\)"):
        m = re.search(pat, prompt)
        if m:
            return m.group(1)
    return ""


def parse_story(text: str, name: str = "story") -> Story:
    story = Story()
    scenes = story.scenes
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        where = f"{name}:{n}"
        if not line or line.startswith("//"):
            continue
        if line.startswith("% "):
            story.title, story.title_en = _parts(line[2:], 2, where)[:2]
            continue
        if line.startswith("& "):
            who, sep, about = line[2:].partition(" = ")
            if not sep:
                raise StoryError(f"{where}: expected '& name = who it is'")
            who = who.strip()
            if who.startswith("("):
                who = who.strip("()")
            else:
                story.names |= {w.lower() for w in who.split()}
            story.cast[who] = about.strip()
            continue
        if line.startswith("# "):
            unit, title, title_en = _parts(line[2:], 3, where)[:3]
            scenes.append(Scene(unit, title, title_en))
            continue
        if not scenes:
            raise StoryError(f"{where}: a line before the first scene")
        sc = scenes[-1]
        mark, rest = line[:2], line[2:].strip()
        if mark == "@ ":
            sc.steps.append(Step("note", en=rest))
        elif mark == "* ":
            pap, en = _parts(rest, 2, where)[:2]
            sc.steps.append(Step("tell", pap=pap, en=en))
        elif mark == "? ":
            q, opts = _choices(rest, where)
            sc.steps.append(Step("ask", prompt=q, options=opts))
        elif mark == "~ ":
            w, opts = _choices(rest, where)
            sc.steps.append(Step("guess", words=[w], options=opts))
        elif mark in ("> ", "x "):
            right = mark == "> "
            p = _parts(rest, 2 if right else 3, where)
            opt = Option(p[0], right, p[1], p[2] if len(p) > 2 else "")
            if sc.steps and sc.steps[-1].kind == "reply":
                sc.steps[-1].options.append(opt)
            else:
                sc.steps.append(Step("reply", who=YOU, options=[opt]))
        elif mark == "+ ":
            en, pap, *alt = _parts(rest, 2, where)
            sc.steps.append(Step("build", who=YOU, prompt=en, pap=pap, en=_said_in(en), alt=alt))
        elif mark == "! ":
            prompt, words, pap, en = _parts(rest, 4, where)[:4]
            sc.steps.append(Step("own", who=YOU, prompt=prompt, words=[w.strip() for w in words.split(",") if w.strip()], pap=pap, en=en))
        elif mark == "= ":
            w, sep, gloss = rest.partition(" = ")
            if not sep:
                raise StoryError(f"{where}: expected '= word = meaning'")
            sc.glosses[w.strip().lower()] = gloss.strip()
        else:
            m = re.match(r"([^:|]{2,24}): (.+)$", line)
            if not m:
                raise StoryError(f"{where}: can't read: {raw!r}")
            pap, en = _parts(m.group(2), 2, where)[:2]
            sc.steps.append(Step("line", who=m.group(1).strip(), pap=pap, en=en))
    for sc in scenes:
        for s in sc.steps:
            if s.kind == "reply" and not (any(o.right for o in s.options) and any(not o.right for o in s.options)):
                raise StoryError(f"{sc.unit}: a reply needs at least one that fits and one that doesn't")
    return story


@lru_cache(maxsize=4)
def load_story(pack_name: str) -> Story:
    """The pack's story with its chats, in the order of the units; one without scenes when the pack has none."""
    base: Path = PACKS_DIR / pack_name
    if not (base / "story.txt").exists():
        return Story()
    story = parse_story((base / "story.txt").read_text(encoding="utf-8"), "story.txt")
    if (base / "chats.txt").exists():
        chats = parse_story((base / "chats.txt").read_text(encoding="utf-8"), "chats.txt").scenes
        for sc in chats:
            sc.chat = True
        order = {u["id"]: n for n, u in enumerate(u for s in read_yaml(base / "path.yaml")["sections"] for u in s["units"])}
        story.scenes = sorted([*story.scenes, *chats], key=lambda s: order.get(s.unit, len(order)))
    return story
