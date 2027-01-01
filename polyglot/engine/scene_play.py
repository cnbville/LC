"""A scene of the story as the learner plays it: what the screen shows, and whether what they pick, build
or write fits. The run's place in the scene and its results live in the LessonRun, as for a lesson.

Every Papiamentu word carries a short meaning for a tap; the ones the course has not taught yet are marked,
so the learner sees which words they could not know. A word the scene is about to ask about keeps its
meaning to itself until the learner has had a go.

A scene that has been read can be played once more "from memory": the questions are gone, and the learner types the
lines, their own and a few short ones of the others, with only the English to go by.
"""

from __future__ import annotations

import random

from ..dictionary import TOKEN, WORDLIKE, Sentence, words_of
from .exercises import Exercises
from .mistake import tile_mistake
from .orders import fit_case, orders
from .patterns import _orig_words
from .story import ACTS, YOU, Scene, Step, Story
from .typed import closest

BUILD_TRIES = 3  # then the line is shown and the story goes on
OWN_TRIES = 3  # goes at a line of the learner's own before a grammar slip is put right for them
SAY_TRIES = 3  # from memory: goes at a line before it is shown
SAY_MAX = 9  # words in a line of the learner's own to say from memory; a longer one is picked or built, as the first time
THEIRS_MAX = 7  # ... and in somebody else's line
THEIRS = 3  # how many of the others' lines are asked for, spread over the scene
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

    @staticmethod
    def _models(s: Step) -> list[tuple[str, str]]:
        """What can be said at a step, with its English: the first one is the story's own."""
        if s.kind == "reply":
            return [(o.text, o.en) for o in s.options if o.right]
        return [(s.pap, s.en), *((a, s.en) for a in s.alt)]

    def _typed(self, s: Step) -> bool:
        """Said from memory by typing it; the rest of the learner's part goes as it went the first time."""
        return s.kind == "line" or s.kind in ("reply", "build") and len(words_of(self._models(s)[0][0])) <= SAY_MAX

    def from_memory(self, scene: Scene, met: set[str]) -> list[int]:
        """The steps the learner does when the scene is played again: every line of their own, and up to THEIRS short
        lines of the others that use only words the course has taught."""
        mine = [i for i, s in enumerate(scene.steps) if s.kind in ("reply", "build", "own")]
        heard: set[str] = set()
        theirs = []
        for i, s in enumerate(scene.steps):
            if s.kind != "line":
                continue
            ws = words_of(s.pap)
            if 3 <= len(ws) <= THEIRS_MAX and s.pap not in heard and not any(t.get("new") for t in self.tokens(s.pap, scene, met)):
                theirs.append(i)
            heard.add(s.pap)
        if len(theirs) > THEIRS:
            theirs = [theirs[round(k * (len(theirs) - 1) / (THEIRS - 1))] for k in range(THEIRS)]
        return sorted({*mine, *theirs})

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

    def screen(self, scene: Scene, met: set[str], seed: int, memory: frozenset[int] | None = None) -> dict:
        """`memory`: the steps the learner does this time, when the scene is played again from memory."""
        steps = []
        for i, s in enumerate(scene.steps):
            out: dict = {"kind": s.kind}
            if memory is not None and s.kind in ("ask", "guess"):
                out["kind"] = "skip"
            elif memory is not None and i in memory and self._typed(s):
                en, theirs = self._models(s)[0][1], s.kind == "line"
                out.update(kind="say", who=s.who if theirs else YOU, en=en, prompt=f"{s.who} says: “{en}”" if theirs else f"You say: “{en}”")
            elif s.kind == "note":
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
            if s.kind == "guess" and memory is None:
                self._hold(scene, steps, i)
        n, of = self.story.place(scene.unit)
        return {
            "unit": scene.unit, "chapter": n, "chapters": of, "chat": scene.chat, "title": scene.title, "title_en": scene.title_en,
            "story": self.story.title, "steps": steps, "memory": memory is not None,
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
              order: list[str] | None = None, answer: str | None = None, give_up: bool = False, names: frozenset[str] = frozenset(),
              memory: bool = False, claim: bool = False) -> dict:
        """One go at step `at`. done: the step is over; ok: it went right first time. `names`: the learner's own people and places."""
        s = scene.steps[at]
        if memory and self._typed(s):
            return self._say(s, scene, tries, met, answer or "", give_up, names, claim)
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
                miss = tile_mistake(order or [], valid, final=False)
                # Only a slip in the order clears the tiles after the right start; a word left out or one too many
                # is named where it is, so the line stays as the learner built it.
                only_order = any(sorted(got_low) == sorted(w.lower() for w in v) for v in valid)
                return {"done": False, "keep": keep if only_order else None, "text": miss["text"]}
            pap = s.pap if fits is None or fits is words else fit_case(fits) + s.pap[-1:]
            return {"done": True, "ok": fits is not None and not tries, "missed": fits is None,
                    "said": {"tokens": self.tokens(pap, scene, met), "en": s.en}}
        return self._own(s, scene, tries, met, answer or "", give_up, names)

    def _say(self, s: Step, scene: Scene, tries: int, met: set[str], text: str, give_up: bool, mine: frozenset[str], claim: bool) -> dict:
        """A line from memory, word by word next to the story's own."""
        models = self._models(s)
        line = {"tokens": self.tokens(models[0][0], scene, met), "en": models[0][1]}
        text = " ".join(text.split())
        if give_up:
            return {"done": True, "ok": False, "missed": True, "said": line}
        if not words_of(text):
            return {"done": False, "free": True, "text": "Type the line in Papiamentu."}
        plain = [self.ex._plain_words(pap) for pap, _ in models]
        every = self.ex.d.everyday
        got = closest(words_of(text), [*plain, *(o for (pap, _), ws in zip(models, plain) for o in orders(pap, ws))], self.ex._same_word, every.full)
        rep = self.ex.proof.read(text, mine | self.names)
        own = {"tokens": self.tokens(rep.fixed, scene, met), "en": models[0][1]}
        if got.right:
            word_for_word = got.model == [w.lower() for w in plain[0]] and not got.back
            notes = [*got.notes, *([every.note(words_of(text), got.model)] if got.back else [])]
            return {"done": True, "ok": not tries, "said": line if word_for_word else own, "text": " ".join(dict.fromkeys(notes))}
        # Good Papiamentu that shares half its words with the line may be another way to say it: "Kon bo ta?" for "Kon ta bai?"
        fair = not rep.unknown and not rep.slips and 2 * sum(not x for x in got.odd) >= len(got.words) and 2 * len(got.missing) <= len(got.goal)
        if claim and fair:
            return {"done": True, "ok": False, "said": own, "example": line}
        if tries + 1 < SAY_TRIES:
            return {"done": False, "text": self.ex._what_is_off(got, rep, "have the line shown"), "tokens": got.marked(text), "can_claim": fair}
        return {"done": True, "ok": False, "missed": True, "said": line, "text": "That was the line."}

    def _own(self, s: Step, scene: Scene, tries: int, met: set[str], text: str, give_up: bool, mine: frozenset[str]) -> dict:
        example = {"tokens": self.tokens(s.pap, scene, met), "en": s.en}
        text = " ".join(text.split())
        if give_up:
            return {"done": True, "ok": False, "missed": True, "said": example}
        words = words_of(text)
        need = [words_of(w) for w in s.words]
        if len(words) < 2:
            return {"done": False, "text": "Make it a whole sentence: two words or more."}
        rep = self.ex.proof.read(text, mine | self.names)
        if rep.unknown:
            names = " A name starts with a capital letter." if any(not u["suggest"] and u["word"] == u["word"].lower() for u in rep.unknown) else ""
            maybe = [u["word"] for u in rep.unknown if u["name"]]  # somebody's name costs no try
            return {"done": False, "text": rep.unknown_text() + names, "names": maybe, "free": len(maybe) == len(rep.unknown)}
        have = words_of(rep.fixed)
        whole = self.ex.d.everyday.full(have)[0]  # "Mi'n por a bin" has por a in it, and no too
        if need and not any(ws[i:i + len(n)] == n for n in need for ws in (have, whole) for i in range(len(ws))):
            return {"done": False, "text": "The spelling is fine. Now use " + _either(s.words) + " in it."}
        if rep.slips and tries + 1 < OWN_TRIES:
            return {"done": False, "text": "Every word is right. One thing: " + rep.slips[0].why}
        out: dict = {"done": True, "ok": not tries and not rep.slips, "said": {"tokens": self.tokens(rep.better, scene, met), "en": "", "mine": True}}
        if rep.better.lower().strip(" .!?") != s.pap.lower().strip(" .!?"):
            out["example"] = example
        if rep.slips:
            out["text"] = "I put it right for you. " + rep.slips[0].why
        elif rep.accents:
            out["text"] = "Watch the accents: " + ", ".join(b for _, b in rep.accents) + "."
        return out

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
