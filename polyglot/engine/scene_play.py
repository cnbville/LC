"""A scene of the story as the learner plays it: what the screen shows, and whether what they pick, build
or write fits. The run's place in the scene and its results live in the LessonRun, as for a lesson.

Every Papiamentu word carries a short meaning for a tap; the ones the course has not taught yet are marked,
so the learner sees which words they could not know. A word the scene is about to ask about keeps its
meaning to itself until the learner has had a go.
"""

from __future__ import annotations

import random

from ..dictionary import TOKEN, WORDLIKE, Sentence, words_of
from ..langpack import _bare
from .exercises import Exercises
from .orders import fit_case, orders
from .patterns import _orig_words
from .story import ACTS, YOU, Scene, Step, Story

BUILD_TRIES = 3  # then the line is shown and the story goes on
MISS = ["Not that one. Read the line again, or tap a word.", "That isn't it. What do the other words tell you?",
        "Not quite. Look at who says it, and what happens next."]


class ScenePlay:
    def __init__(self, ex: Exercises, story: Story):
        self.ex = ex
        self.pack = ex.pack
        self.d = ex.d
        self.story = story
        self.names = story.names | ex.pool.names

    # ------------------------------------------------------------------ what the screen shows
    @staticmethod
    def acts(scene: Scene) -> list[int]:
        """The steps that ask something of the learner, by their place in the scene."""
        return [i for i, s in enumerate(scene.steps) if s.kind in ACTS]

    def tokens(self, text: str, scene: Scene, met: set[str]) -> list[dict]:
        origs, breaks, _ = _orig_words(text)
        low = [w.lower() for w in origs]
        special: dict[int, str] = {}
        for key, gloss in scene.glosses.items():  # "awor ei = just now" is about two words together
            ks = words_of(key)
            for i in range(len(low) - len(ks) + 1):
                if low[i:i + len(ks)] == ks:
                    special.update({j: gloss for j in range(i, i + len(ks))})
        out: list[dict] = []
        i = -1
        for t in TOKEN.findall(text):
            if not WORDLIKE.match(t):
                out.append({"t": t})
                continue
            i += 1
            w = low[i]
            name = origs[i][:1].isupper() and (w in self.names or (i > 0 and i not in breaks))
            gloss = special.get(i) or ("" if name else self.d.lookup_brief(w))
            tok: dict = {"t": t}
            if gloss:
                tok["help"] = gloss
                if not self.ex._is_known(w, met):
                    tok["new"] = True
            out.append(tok)
        return out

    def screen(self, scene: Scene, met: set[str], seed: int) -> dict:
        steps = []
        for i, s in enumerate(scene.steps):
            out: dict = {"kind": s.kind}
            if s.kind == "note":
                out["en"] = s.en
            elif s.kind in ("line", "tell"):
                out.update(who=s.who, tokens=self.tokens(s.pap, scene, met), en=s.en)
            elif s.kind in ("ask", "guess"):
                out["prompt"] = s.prompt if s.kind == "ask" else f"What does “{s.words[0]}” mean here?"
                out["options"] = self._shuffled([o.text for o in s.options], seed, i)
            elif s.kind == "reply":
                out["prompt"] = "What do you say?"
                out["options"] = self._shuffled([o.text for o in s.options], seed, i)
                # A button's words can't be tapped, so the ones that are new go under the choices.
                fresh: dict[str, str] = {}
                for o in s.options:
                    fresh.update({t["t"].lower(): t["help"] for t in self.tokens(o.text, scene, met) if t.get("new")})
                out["fresh"] = [{"w": w, "help": h} for w, h in fresh.items()]
            elif s.kind == "build":
                out["prompt"] = s.prompt
                out["tiles"] = self._tiles(s, met)["tiles"]
            elif s.kind == "own":
                out.update(prompt=s.prompt, words=s.words)
            steps.append(out)
        for i, s in enumerate(scene.steps):
            if s.kind == "guess":
                self._hold(scene, steps, i)
        n = self.story.number(scene.unit)
        return {
            "unit": scene.unit, "chapter": n, "chapters": len(self.story.scenes), "title": scene.title, "title_en": scene.title_en,
            "story": self.story.title, "steps": steps,
            "people": [{"name": w, "about": self.story.cast.get(w, "")} for w in scene.speakers],
            "tones": {w: i for i, w in enumerate(self.story.cast)},  # so a face keeps its colour through the story
        }

    @staticmethod
    def _shuffled(options: list[str], seed: int, i: int) -> list[str]:
        out = list(options)
        random.Random(f"{seed}:{i}").shuffle(out)  # the same order when the scene is opened again
        return out

    @staticmethod
    def _hold(scene: Scene, steps: list[dict], at: int) -> None:
        """Keep the meaning of the words a question is about back until that question is done."""
        asked = set(words_of(scene.steps[at].words[0]))
        left = 2
        for j in range(at - 1, -1, -1):
            if scene.steps[j].kind not in ("line", "tell"):
                continue
            hit = [t for t in steps[j]["tokens"] if t["t"].lower().replace("’", "'") in asked]
            for t in hit:
                t["hold"] = at
            left -= 1
            if hit or not left:
                break

    def _tiles(self, s: Step, met: set[str]) -> dict:
        sent = Sentence(id="story", pap=s.pap, en=s.en, source="story", words=words_of(s.pap), authored=True, alt=tuple(s.alt))
        return self.ex._tiles(sent, met)

    # ------------------------------------------------------------------ does it fit?
    def check(self, scene: Scene, at: int, tries: int, met: set[str], *, option: str | None = None,
              order: list[str] | None = None, answer: str | None = None, give_up: bool = False) -> dict:
        """One go at step `at`. done: the step is over; ok: it went right first time."""
        s = scene.steps[at]
        if s.kind in ("ask", "guess", "reply"):
            right = next(o for o in s.options if o.right)
            got = right if give_up else next((o for o in s.options if o.text == (option or "").strip()), None)
            if got is None:
                return {"done": False, "text": "Pick one of the answers."}
            if not got.right:
                return {"done": False, "wrong": got.text, "text": got.why or MISS[tries % len(MISS)], "en": got.en}
            said = {"text": got.text}
            if s.kind == "reply":
                said = {"tokens": self.tokens(got.text, scene, met), "en": got.en}
            return {"done": True, "ok": not tries and not give_up, "said": said}
        if s.kind == "build":
            words = self.ex._plain_words(s.pap)
            valid = [words, *orders(s.pap, words), *(self.ex._plain_words(a) for a in s.alt)]
            got_low = [w.lower() for w in (order or [])]
            fits = next((v for v in valid if [w.lower() for w in v] == got_low), None)
            if fits is None and not give_up and tries + 1 < BUILD_TRIES:
                # How much of it is right from the start: those tiles can stay.
                keep = max((sum(1 for _ in _same_start(got_low, [w.lower() for w in v])) for v in valid), default=0)
                text = "Not quite in that order." + (f" The first {keep} are right." if keep > 1 else " The first one is right." if keep else "")
                return {"done": False, "keep": keep, "text": text}
            pap = s.pap if fits is None or fits is words else fit_case(fits) + s.pap[-1:]
            return {"done": True, "ok": fits is not None and not tries, "missed": fits is None,
                    "said": {"tokens": self.tokens(pap, scene, met), "en": s.en}}
        return self._own(s, scene, tries, met, answer or "", give_up)

    def _own(self, s: Step, scene: Scene, tries: int, met: set[str], text: str, give_up: bool) -> dict:
        example = {"tokens": self.tokens(s.pap, scene, met), "en": s.en}
        text = " ".join(text.split())
        if give_up:
            return {"done": True, "ok": False, "missed": True, "said": example}
        words = words_of(text)
        need = [words_of(w) for w in s.words]
        if len(words) < 2:
            return {"done": False, "text": "Make it a whole sentence: two words or more."}
        fixed, notes, unknown = self._spelling(text)
        if unknown:
            names = " A name starts with a capital letter." if any(w == w.lower() for w in unknown) else ""
            return {"done": False, "text": "I don't know " + ", ".join(f"“{w}”" for w in unknown) + ". Check the spelling, or use words from the lessons." + names}
        have = words_of(fixed)
        if need and not any(have[i:i + len(n)] == n for n in need for i in range(len(have))):
            return {"done": False, "text": "The spelling is fine. Now use " + _either(s.words) + " in it."}
        out: dict = {"done": True, "ok": not tries, "said": {"tokens": self.tokens(fixed, scene, met), "en": "", "mine": True}}
        if fixed.lower().strip(" .!?") != s.pap.lower().strip(" .!?"):
            out["example"] = example
        if notes:
            out["text"] = "Watch the accents: " + ", ".join(notes) + "."
        return out

    def _spelling(self, text: str) -> tuple[str, list[str], list[str]]:
        """The text with missing accents put in, which words that was, and the words that can't be placed."""
        origs, breaks, _ = _orig_words(text)
        notes, unknown = [], []
        for i, w in enumerate(origs):
            lw = w.lower()
            if self.pack._accepted(lw) or "'" in lw or lw in self.names or (w[:1].isupper() and i > 0 and i not in breaks):
                continue
            fix = self.pack.accent_fixes.get(_bare(lw))
            if fix:
                notes.append(fix)
                right = fix[0].upper() + fix[1:] if w[:1].isupper() else fix
                text = text.replace(w, right, 1)
            else:
                unknown.append(w)
        return text, notes, unknown

    # ------------------------------------------------------------------ afterwards
    def fresh_words(self, scene: Scene, met: set[str]) -> list[dict]:
        """Words from the lines that the course has not taught yet, with their meaning here."""
        out: dict[str, str] = {}
        for text in [s.pap for s in scene.steps if s.kind in ("line", "tell")]:
            for t in self.tokens(text, scene, met):
                if t.get("new"):
                    out.setdefault(t["t"].lower(), t["help"])
        return [{"form": w, "gloss": g} for w, g in out.items()]

    def transcript(self, scene: Scene, met: set[str], results: list[dict] | None = None) -> list[dict]:
        """The scene as it reads when it is done, with the learner's own lines in it."""
        mine = {r["step"]: r.get("said") for r in results or []}
        out = []
        for i, s in enumerate(scene.steps):
            if s.kind == "note":
                out.append({"who": "", "note": True, "en": s.en})
            elif s.kind in ("line", "tell"):
                out.append({"who": s.who, "tokens": self.tokens(s.pap, scene, met), "en": s.en})
            elif s.kind in ("reply", "build", "own"):
                said = mine.get(i)
                if not said or not said.get("tokens"):
                    o = next((o for o in s.options if o.right), None)
                    said = {"tokens": self.tokens(o.text if o else s.pap, scene, met), "en": o.en if o else s.en}
                out.append({"who": YOU, "tokens": said["tokens"], "en": said.get("en", "")})
        return out


def _same_start(a: list[str], b: list[str]):
    for x, y in zip(a, b):
        if x != y:
            return
        yield x


def _either(words: list[str]) -> str:
    ws = [f"“{w}”" for w in words]
    return ws[0] if len(ws) == 1 else ", ".join(ws[:-1]) + " or " + ws[-1]
