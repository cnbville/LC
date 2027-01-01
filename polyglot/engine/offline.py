"""Practice with no model and no internet, built on the word database and real sentences.

Still the same idea as the tutor: the learner works a word out from a real sentence instead of
being told it. Three kinds of task, each a different way of meeting a word:

  spot     a real sentence with its English translation: "which word means 'eat'?"  (works from zero)
  meaning  a real sentence with one word marked: "what does it mean here?"         (reading)
  gap      a real sentence with the word taken out: write it in                       (writing)

Each has a short hint ladder ending in the answer. Results go into the same learner profile and
spacing schedule as the tutor's, so a word met offline comes back in the tutor later and the other
way round.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import Episode, Learner, StudySession, utcnow
from ..dictionary import TOKEN, WORDLIKE, Dictionary, Sentence, words_of
from ..langpack import Item, LanguagePack, _bare
from ..number_words import in_english
from .pool import Use, load_pool
from .profile import Profile, puzzle_credit

SESSION_GAP = timedelta(minutes=20)  # a pause longer than this starts a new offline session
OPTIONS_CREDIT = 0.2  # picking from a list never counts as knowing it
CLAIM_CREDIT = 0.4  # "I meant that" after seeing the answer
SITS_WELL = 0.5  # mastery from which a word waits longer before it comes back

_EN_STEM = re.compile(r"(ing|ed|es|s|ly)$")
_STOP = {"the", "a", "an", "to", "of", "be", "is", "are", "and", "or", "in", "on", "for", "it", "as", "at", "by",
         "with", "do", "does", "something", "someone", "thing", "one", "also", "e", "g", "eg", "etc", "very", "not"}


def _stem(w: str) -> str:
    w = w.lower()
    return _EN_STEM.sub("", w) if len(w) > 4 else w


@lru_cache(maxsize=8192)
def _content_words(text: str) -> frozenset[str]:
    return frozenset(_stem(w) for w in re.findall(r"[a-zà-ÿ]+", text.lower()) if w not in _STOP)


@lru_cache(maxsize=8192)
def _en_forms(w: str, describing: bool = False) -> frozenset[str]:
    """Other English shapes of a gloss word: smaller and smallest for small, bigger for big, happier for happy,
    houses, running, worked. "Kòrsou ta mas chikí": the learner who writes "smaller" has understood chikí."""
    from .. import english

    out = {w, english.plural(w), english.doing(w), english.past(w), english.done(w), english.does(w)}
    if describing and len(w) >= 2 and w.isalpha():  # only words that describe: no "runner" for run
        stems = [w]
        if w.endswith("e"):
            stems.append(w[:-1])
        if w.endswith("y") and len(w) > 2 and w[-2] not in "aeiou":
            stems.append(w[:-1] + "i")
        if len(w) >= 3 and w[-1] not in "aeiouwxy" and w[-2] in "aeiou" and w[-3] not in "aeiou":
            stems.append(w + w[-1])  # big -> bigg-er
        for st in stems:
            out |= {st + "er", st + "est", st + "ly"}
    return frozenset(x.lower() for x in out if x)


@dataclass(frozen=True)
class Shown:
    """The sentences a learner has met, with how long ago each one was (0 = in the last exercise)."""
    lately: dict[str, int] = field(default_factory=dict)  # in the last exercises, whatever they were about
    here: dict[str, int] = field(default_factory=dict)  # in the exercises about this word or pattern

    def cost(self, sid: str) -> float:
        """A sentence met a moment ago teaches little the second time, and a word that comes back days later is
        only known if it's understood in a new sentence. So a new one comes first, then the one longest ago."""
        ago, turns = self.lately.get(sid), self.here.get(sid)
        return ((0.0 if ago is None else 0.9 if ago < 15 else 0.5 if ago < 40 else 0.25)
                + (0.0 if turns is None else max(0.1, 0.45 - 0.03 * turns)))


class OfflinePractice:
    def __init__(self, db: Session, pack: LanguagePack, dictionary: Dictionary, settings: Settings, rng: random.Random | None = None,
                 pack_name: str = "papiamentu_cw"):
        self.level: float | None = None  # how hard the sentences may be, set by the course (Path.level); without one, the learner's own
        self.coming: list[str] | None = None  # the next new words, in the order of the course; without one, the easiest first
        self.db = db
        self.pack = pack
        self.d = dictionary
        self.pool = load_pool(pack, dictionary, pack_name)
        self.s = settings
        self.profile = Profile(db, settings)
        self.rng = rng or random.Random()

    # ------------------------------------------------------------------ choosing what comes next
    def _level(self, learner: Learner) -> float:
        return (learner.level or 0) if self.level is None else self.level

    def _session(self, learner: Learner) -> StudySession:
        last = self.db.scalars(
            select(StudySession).where(StudySession.learner_id == learner.id, StudySession.mode == "offline")
            .order_by(StudySession.id.desc())
        ).first()
        now = utcnow()
        if last and last.ended_at and now - last.ended_at < SESSION_GAP:
            last.ended_at = now
            return last
        ss = StudySession(learner_id=learner.id, mode="offline", started_at=now, ended_at=now)
        self.db.add(ss)
        self.db.flush()
        return ss

    def _forms(self, it: Item) -> list[str]:
        """The written forms of an item that can be found in a sentence."""
        return self.pool.forms(it)

    def _known(self, learner: Learner) -> set[str]:
        out: set[str] = set()
        for li in self.profile.usable(learner):
            it = self.pack.items.get(li.item_id)
            if it:
                out.update(w for f in self._forms(it) for w in words_of(f))
        return out

    def _practisable(self, it: Item) -> bool:
        """The bank has at least one sentence that shows the item in the meaning the course teaches."""
        return bool(self.pool.uses(it.id))

    def _shown(self, learner: Learner, item_id: str) -> Shown:
        """What the learner has seen in the last exercises, and in all the ones about this word or pattern."""
        def places(n: int, *where) -> dict[str, int]:
            rows = self.db.scalars(
                select(Episode.scene).where(Episode.learner_id == learner.id, Episode.kind.in_(("lesson", "offline")), *where)
                .order_by(Episode.id.desc()).limit(n)
            ).all()
            out: dict[str, int] = {}
            for i, sc in enumerate(rows):
                for sid in [(sc or {}).get("sentence"), *((sc or {}).get("also") or [])]:
                    if sid:
                        out.setdefault(sid, i)
            return out

        return Shown(places(80), places(30, Episode.item_id == item_id))

    def _recent_targets(self, learner: Learner, n: int = 6) -> list[str]:
        rows = self.db.scalars(
            select(Episode.item_id).where(Episode.learner_id == learner.id, Episode.kind == "offline")
            .order_by(Episode.id.desc()).limit(n)
        ).all()
        return list(rows)

    def _new_items(self, learner: Learner, seen: set[str]) -> list[str]:
        """Words to meet for the first time, a dozen at most."""
        if self.coming is not None:
            return [i for i in self.coming if i not in seen and self._practisable(self.pack.items[i])][:12]
        ceiling = max(1, int(learner.level or 0) + 1 + self.profile.difficulty_offset(learner))
        ready = {li.item_id for li in self.profile.usable(learner)}
        new: list[str] = []
        for it in self.pack.items_by_difficulty():
            if it.difficulty > ceiling and len(new) >= 4:  # past the ceiling only when the level is used up
                break
            # Patterns and words with no sentence here can only be taught by the tutor; they don't block offline.
            needs = [r for r in it.requires if self._practisable(self.pack.items[r])]
            if it.id not in seen and all(r in ready for r in needs) and self._practisable(it):
                new.append(it.id)
            if len(new) >= 12:
                break
        return new

    def _candidates(self, learner: Learner) -> tuple[list[str], list[str], list[str], list[str]]:
        """What is due, what is new, what was met but hasn't landed, and the rest of what was met."""
        rows = [li for li in self.profile.all(learner) if li.item_id in self.pack.items]
        due = [li.item_id for li in self.profile.due(learner) if li.item_id in self.pack.items]
        new = self._new_items(learner, {li.item_id for li in rows})
        # Words met but not landed yet (failed, or needed many hints): another sentence, before they are due.
        shaky = [li.item_id for li in sorted(rows, key=lambda x: x.mastery) if li.item_id not in due and li.mastery < 0.25]
        day = utcnow().date().isoformat()
        rest = sorted((li for li in rows if li.item_id not in due and li.item_id not in shaky),
                      key=lambda li: (day in (li.days_correct or []), li.mastery))  # right today already: last
        return due, new, shaky, [li.item_id for li in rest]

    def next_task(self, learner: Learner, kind: str | None = None) -> dict:
        due, new, shaky, rest = self._candidates(learner)
        recent = set(self._recent_targets(learner))
        fresh = lambda ids: [i for i in ids if i not in recent]
        order = fresh(due) + fresh(shaky) + fresh(new[:4]) + fresh(rest)
        if self.rng.random() < 0.4 and new:
            order = fresh(new) + order
        order += fresh(new) + [i for i in due + new + shaky + rest if i in recent]
        known = self._known(learner)
        for item_id in dict.fromkeys(order):
            task = self._build(learner, self.pack.items[item_id], known, kind, is_new=item_id in new)
            if task:
                return task
        return {"task": None, "message": "Nothing to practise right now: every word at your level is learned and nothing is due. "
                "Read something in the Reader, or come back tomorrow for the checks."}

    def _pick_sentence(self, it: Item, known: set[str], need_en: bool, exclude: set[str] = frozenset(),
                       level: float = 0, shown: Shown | None = None, cue: bool = False) -> Use | None:
        uses = [u for u in self.pool.uses(it.id) if u.s.id not in exclude and (u.s.en or not need_en)]
        if cue:
            uses = [u for u in uses if self._cue(it, u.s, u.form)]
        if not uses:
            return None
        target_len = 7 + 2 * min(level, 6)  # beginners get short sentences, so the context stays small
        shown = shown or Shown()

        def cost(u: Use) -> float:
            s = u.s
            unknown = sum(1 for w in s.words if w not in known and (w not in self.d.entries or self.d.entries[w].count < 3000))
            return (unknown / max(1, len(s.words)) + 0.04 * max(0, len(s.words) - target_len) + shown.cost(s.id)
                    + (0.0 if s.en else 0.3) + self.rng.random() * 0.1)

        return min(uses, key=cost)

    def _cue(self, it: Item, s: Sentence, form: str) -> str | None:
        """An English word from the translation that stands for the item, so "which word means X" is fair."""
        if not s.en:
            return None
        en_words = [w for w in re.findall(r"[A-Za-z']+", s.en) if "'" not in w]  # "there's a beach over there": the last one
        gloss = it.sense(form).split("(")[0]
        for part in re.split(r"[;,/]", gloss):
            words = [w for w in re.findall(r"[a-z']+", part.lower()) if w not in _STOP]
            if len(words) != 1:
                continue
            g = words[0]
            for w in en_words:
                lw = w.lower()
                if lw == g or (len(g) > 3 and (lw.startswith(g) and len(lw) - len(g) <= 3)):
                    return w if g.capitalize() in part else lw  # "January" keeps its capital, the first word of a sentence doesn't
        return None

    def _build(self, learner: Learner, it: Item, known: set[str], kind: str | None, is_new: bool) -> dict | None:
        li = self.profile.get(learner, it.id, create=False)
        done_kinds = {c.split(":", 1)[1] for c in (li.contexts if li else []) if c.startswith("offline:")}
        shown = self._shown(learner, it.id)
        kinds = [kind] if kind else self._kind_order(learner, is_new, done_kinds)
        for k in kinds:
            u = self._pick_sentence(it, known, need_en=(k == "spot"), level=self._level(learner), shown=shown, cue=(k == "spot"))
            if u:
                return self._create(learner, it, u, k)
        return None

    def _kind_order(self, learner: Learner, is_new: bool, done: set[str]) -> list[str]:
        if is_new:
            # Beginners get the translation half the time; later mostly the sentence alone.
            spot_first = self.rng.random() < (0.5 if self._level(learner) < 4 else 0.2)
            base = ["spot", "meaning"] if spot_first else ["meaning", "spot"]
        else:
            base = ["gap", "meaning", "spot"]
            fresh = [k for k in base if k not in done]  # a new kind of use counts as a new context
            base = fresh + [k for k in base if k in done]
        return base

    def _create(self, learner: Learner, it: Item, u: Use, kind: str) -> dict:
        ss = self._session(learner)
        s, form = u.s, u.form
        tokens = self._tokens(s.pap, form, u.at)
        scene = {"type": kind, "form": form, "at": list(u.at), "sentence": s.id, "pap": s.pap, "en": s.en, "source": s.origin,
                 "cue": self._cue(it, s, u.form) if kind == "spot" else None, "tries": 0, "answered": False}
        ep = Episode(session_id=ss.id, learner_id=learner.id, item_id=it.id, kind="offline", step=kind, scene=scene)
        self.db.add(ep)
        self.db.flush()
        return {"task": self._public(ep, tokens)}

    def _tokens(self, text: str, form: str, at: list[int] | tuple[int, ...] | None = None) -> list[dict]:
        """Tokens of the sentence, with the target's tokens marked, for display."""
        if at:
            return self._tokens_at(text, set(at))
        toks = re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*|\d+|\s+|[^\w\s]", text)
        target = form.split()
        out = []
        i = 0
        while i < len(toks):
            t = toks[i]
            words = [x for x in toks[i:i + 2 * len(target)] if x.strip()]
            if t.strip() and [w.lower() for w in words[: len(target)]] == target or (len(target) == 1 and self._is_form(t, form)):
                span = 0
                taken = 0
                while taken < len(target) and i + span < len(toks):
                    if toks[i + span].strip():
                        taken += 1
                    span += 1
                out.append({"t": "".join(toks[i:i + span]), "target": True})
                i += span
                continue
            out.append({"t": t})
            i += 1
        return out

    @staticmethod
    def _tokens_at(text: str, at: set[int]) -> list[dict]:
        """The same, when it is known which words are the target; a phrase becomes one marked piece."""
        out: list[dict] = []
        wi = -1
        for t in TOKEN.findall(text):
            word = bool(WORDLIKE.match(t))
            wi += word
            hit = word and wi in at
            if hit and out and out[-1].get("target") and wi - 1 in at:
                out[-1]["t"] += t
            elif not word and out and out[-1].get("target") and wi + 1 in at and wi in at:
                out[-1]["t"] += t  # the space inside "bon dia"
            else:
                out.append({"t": t, "target": True} if hit else {"t": t})
        return out

    def _is_form(self, tok: str, form: str) -> bool:
        w = tok.lower().replace("’", "'")
        if w == form or w == form + "nan":
            return True
        return form[-1:] in "aei" and w == form[:-1] + {"a": "á", "e": "é", "i": "í"}[form[-1]]

    def _public(self, ep: Episode, tokens: list[dict] | None = None) -> dict:
        sc = ep.scene
        it = self.pack.items[ep.item_id]
        tokens = tokens or self._tokens(sc["pap"], sc["form"], sc.get("at"))
        if sc["type"] == "gap":
            shown = [{"t": "_____", "gap": True} if t.get("target") else {"t": t["t"]} for t in tokens]
        elif sc["type"] == "spot":
            shown = [{"t": t["t"]} for t in tokens]
        else:
            shown = tokens
        prompts = {
            "spot": f"Which word in the Papiamentu means “{sc.get('cue')}”? Tap it.",
            "meaning": "What does the marked word mean here? Work it out from the rest of the sentence.",
            "gap": "Which Papiamentu word goes in the gap?",
        }
        clue = None
        if sc["type"] == "gap" and not sc["en"]:
            clue = f"It means: {it.sense(sc['form'])}"
        return {
            "id": ep.id, "type": sc["type"], "item": it.id, "level": it.difficulty, "prompt": prompts[sc["type"]],
            "tokens": shown, "english": sc["en"] if sc["type"] in ("spot", "gap") else "", "clue": clue,
            "source": sc["source"], "rung": ep.hint_rung, "max_rungs": len(self._ladder(sc["type"])),
            "new": not self.db.scalars(select(Episode.id).where(Episode.learner_id == ep.learner_id, Episode.item_id == ep.item_id,
                                                                Episode.id != ep.id)).first(),
        }

    # ------------------------------------------------------------------ hints
    def _ladder(self, kind: str) -> list[str]:
        return {"spot": ["shape", "narrow", "reveal"], "meaning": ["another", "translation", "options", "reveal"],
                "gap": ["shape", "options", "reveal"]}[kind]

    def hint(self, learner: Learner, ep: Episode) -> dict:
        sc = dict(ep.scene)
        ladder = self._ladder(sc["type"])
        if sc.get("answered") or ep.hint_rung >= len(ladder):
            return {"hint": None}
        step = ladder[ep.hint_rung]
        ep.hint_rung += 1
        ep.max_rung = max(ep.max_rung, ep.hint_rung)
        it = self.pack.items[ep.item_id]
        entry = self.d.entries.get(sc["form"])
        out: dict = {"rung": ep.hint_rung, "step": step}
        if step == "shape":
            n = len(sc["form"].replace(" ", ""))
            out["text"] = f"It starts with “{sc['form'][0]}” and has {n} letter{'s' if n != 1 else ''}" + (
                " (two words)." if " " in sc["form"] else ".")
        elif step == "narrow":
            words = [w for w in dict.fromkeys(words_of(sc["pap"])) if w != sc["form"] and not self._is_form(w, sc["form"])]
            others = self.rng.sample(words, min(2, len(words)))
            out["narrow"] = sorted(others + [sc["form"]], key=lambda w: self.rng.random())
            out["text"] = "It's one of these: " + ", ".join(out["narrow"])
        elif step == "another":
            u2 = self._pick_sentence(it, self._known(learner), need_en=False, exclude={sc["sentence"]},
                                     level=self._level(learner))
            if u2:
                out["sentence"] = {"tokens": self._tokens(u2.s.pap, u2.form, u2.at), "source": u2.s.origin}
                out["text"] = "Here it is in another sentence."
            else:
                return self.hint(learner, ep)
        elif step == "translation":
            if sc["en"]:
                out["text"] = f"The whole sentence in English: “{sc['en']}”"
            else:
                bits = []
                if entry and entry.pos:
                    p = entry.pos.split(",")[0]
                    bits.append(f"It's {'an' if p[0] in 'aeiou' else 'a'} {p}.")
                if entry and entry.es:
                    bits.append(f"In Spanish: {entry.es[0]}.")
                elif entry and entry.nl:
                    bits.append(f"In Dutch: {entry.nl[0]}.")
                if not bits:
                    return self.hint(learner, ep)
                out["text"] = " ".join(bits)
        elif step == "options":
            out["options"] = self._options(it, sc["type"], sc["form"])
            sc["options"] = out["options"]
            out["text"] = "Pick one."
        elif step == "reveal":
            out.update(self._reveal(learner, ep, sc, credit=0.0, success=False))
            sc = dict(ep.scene)
        ep.scene = sc
        self.db.flush()
        return {"hint": out}

    def _options(self, it: Item, kind: str, form: str) -> list[str]:
        """The right answer among three wrong ones of the same sort (a day among days, a verb among verbs)."""
        picks = self._rivals(it, form)
        opts = [f for _, f in picks] + [form] if kind == "gap" else [o.sense(f) for o, f in picks] + [it.sense(form)]
        opts = list(dict.fromkeys(opts))
        self.rng.shuffle(opts)
        return opts

    def _pos(self, form: str) -> str:
        e = self.d.entries.get(form)
        return e.pos.split(",")[0].strip() if e and e.pos else ""

    def _rivals(self, it: Item, form: str, n: int = 3, known: set[str] | None = None, near: list[str] | None = None,
                skip: set[str] | None = None) -> list[tuple[Item, str]]:
        """Items that make fair wrong options: the same family first (days, colours, little words), then the
        same kind of word, words the learner has met before others. Never one that could also be right."""
        family = set(self.pool.contrast(form))
        pos = self._pos(form)
        near_ids = set(near or [])
        skip = skip or set()
        gloss = _content_words(it.sense(form))
        rows = []
        for o in self.pack.items.values():
            if (o.id == it.id and not it.senses) or o.kind == "pattern" or (o.kind != it.kind and not (o.kind in ("word", "chunk") and it.kind in ("word", "chunk"))):
                continue
            for f in self._forms(o):
                if f == form or f in skip or self.pool.alike(f, form) or (gloss and gloss & _content_words(o.sense(f))):
                    continue
                fam = f in family
                if not fam and (abs(o.difficulty - it.difficulty) > 2 or (" " in f) != (" " in form)):
                    continue
                met = known is None or all(w in known for w in f.split())
                same = bool(pos) and self._pos(f) == pos
                rank = (0 if fam else 1 if same else 3) + (0 if met else 1.5) - (0.5 if o.id in near_ids else 0)
                rows.append((rank, self.rng.random(), o, f))
        rows.sort(key=lambda r: r[:2])
        out: list[tuple[Item, str]] = []
        for _, _, o, f in rows:
            if all((o.id != x.id or o.senses) and not self.pool.alike(f, y) for x, y in out):
                out.append((o, f))
            if len(out) == n:
                break
        return out

    # ------------------------------------------------------------------ answers
    def answer(self, learner: Learner, ep: Episode, answer: str | None = None, token: str | None = None,
               option: str | None = None) -> dict:
        sc = dict(ep.scene)
        if sc.get("answered"):
            return {"done": True, "already": True}
        it = self.pack.items[ep.item_id]
        sc["tries"] = sc.get("tries", 0) + 1
        ep.scene = sc
        right, note = False, ""
        if option is not None:
            right = option in (it.sense(sc["form"]), sc["form"])
            if right:
                out = self._reveal(learner, ep, sc, credit=OPTIONS_CREDIT, success=False, verdict="right_with_options")
                out["correct"] = option  # the pick was right: it is shown as right, not as a miss
                return out
        elif sc["type"] == "spot":
            key, _ = self.d.resolve(token or "")
            right = (token or "").lower() in sc["form"].split() or self._is_form(token or "", sc["form"]) or (key == sc["form"])
        elif sc["type"] == "meaning":
            right = self._meaning_matches(it, sc["form"], answer or "")
        elif sc["type"] == "gap":
            a = (answer or "").strip().lower().strip(".!?")
            right = a == sc["form"] or self._is_form(a, sc["form"])
            if not right and self.pool.alike(a, sc["form"]) and a:
                right, note = True, f"“{a}” works here too. The sentence has “{sc['form']}”."
            if not right and _bare(a) == _bare(sc["form"]):
                right, note = True, f"Right word. Written with its accents it's “{sc['form']}”."
            every = self.d.everyday
            if not right and a and every.full(words_of(a))[0] == every.full(words_of(sc["form"]))[0]:  # awo for awor, mi no for mi'n
                right, note = True, every.note(words_of(a), words_of(sc["form"]))
        if right:
            # Calibrated so one clean success makes the word usable (profile.USABLE), as in the tutor.
            if sc["type"] == "meaning":
                credit = min(1.0, puzzle_credit(ep.max_rung, reasoning_shown=len((answer or "").split()) >= 4) + 0.1)
            elif sc["type"] == "gap":
                credit = max(0.1, 0.9 - 0.15 * ep.max_rung)
            else:
                credit = max(0.1, 0.6 - 0.12 * ep.max_rung)
            out = self._reveal(learner, ep, sc, credit=credit, success=True, verdict="right")
            if note:
                out["note"] = note
            return out
        if sc["tries"] >= 3:
            out = self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
            if sc["type"] in ("spot", "gap"):
                out["mistake"] = self._what_you_gave(sc, answer or option, token)
            if sc.get("options"):  # the list is on screen: mark the right one in it
                out["correct"] = sc["form"] if sc["type"] == "gap" else it.sense(sc["form"])
            return out
        ep.scene = sc
        self.db.flush()
        return {"done": False, "verdict": "not_yet", "tries": sc["tries"],
                "text": " ".join(x for x in (self._what_you_gave(sc, answer or option, token), {
                    "spot": "Look at where the English word sits in its sentence.",
                    "meaning": "What would make sense in that sentence? A hint can help.",
                    "gap": "Check the English again, or take a hint."}[sc["type"]]) if x) if sc["type"] != "meaning"
                else "Not quite. What would make sense in that sentence? A hint can help."}

    def _what_you_gave(self, sc: dict, answer: str | None, token: str | None) -> str:
        """The learner's own word, and what it means: why it doesn't fit, rather than a general "no"."""
        from .mistake import word_mistake
        mine = (token if sc["type"] == "spot" else answer) or ""
        mine = mine.strip().strip(".!?")
        said = word_mistake(mine, self.d.lookup_brief, right=sc["form"] if sc["type"] == "gap" else "", known=bool(self.d.resolve(mine)[0]) if mine else True)
        if said:
            return said
        return f"Not “{mine}”." if mine else "Not that one."

    def _meaning_matches(self, it: Item, form: str, answer: str) -> bool:
        if not answer.strip():
            return False
        gloss = it.sense(form)
        if answer.strip(" .").isdecimal():  # somebody who types 12 for diesdos has understood it
            answer = in_english(int(answer.strip(" ."))) or answer
        # Little words like "at" or "a" are stop words: an answer that is one of the gloss's parts counts as it is.
        parts = {p.strip() for p in re.split(r"[,;/]", re.sub(r"\(.*?\)", "", gloss.lower())) if p.strip()}
        if answer.strip().lower().strip(".!? ") in parts:
            return True
        words = set(re.findall(r"[a-z']+", answer.lower()))
        if any(p in words for p in parts if " " not in p) and len(words) <= 3:
            return True
        # Another shape of the same word: "smaller" for small, "houses" for house, "running" for run.
        entry = self.d.entries.get(form)
        describing = bool(entry and ("adjective" in entry.pos or "adverb" in entry.pos))
        senses = parts | {x.strip() for g in (entry.en if entry else []) for x in re.split(r"[,;/]", re.sub(r"\(.*?\)", "", g.lower()))}
        shapes = {f for p in senses if " " not in p and p.isalpha() for f in _en_forms(p, describing)}
        if words & shapes and len(words) <= 3:
            return True
        want = set(_content_words(gloss))
        e = self.d.entries.get(form)
        if e:
            for g in e.en + e.nl + e.es:
                want |= _content_words(g)
        return bool(_content_words(answer) & want)

    def claim(self, learner: Learner, ep: Episode) -> dict:
        """After the reveal: "that's what I meant". Counts, but less than a match."""
        sc = dict(ep.scene)
        if not sc.get("answered") or sc.get("claimed") or ep.outcome.get("success"):
            return {"ok": False}
        sc["claimed"] = True
        ep.scene = sc
        self._record(learner, ep, CLAIM_CREDIT, True)
        ep.outcome = {**ep.outcome, "success": True, "credit": CLAIM_CREDIT, "claimed": True}
        self.db.flush()
        return {"ok": True}

    def _reveal(self, learner: Learner, ep: Episode, sc: dict, *, credit: float, success: bool, verdict: str = "shown") -> dict:
        sc["answered"] = True
        ep.scene = sc
        ep.step = "done"
        ep.finished = True
        ep.finished_at = utcnow()
        ep.outcome = {"success": success, "credit": credit, "rungs": ep.max_rung, "verdict": verdict, "type": sc["type"]}
        li = self._record(learner, ep, credit, success)
        it = self.pack.items[ep.item_id]
        return {
            "done": True, "verdict": verdict, "success": success,
            "answer": {"form": sc["form"] if it.senses else it.form, "gloss": it.sense(sc["form"]), "word": sc["form"]},
            "item": {"form": it.form, "gloss": it.gloss},
            "full": {"pap": sc["pap"], "en": sc["en"], "source": sc["source"],
                     "tokens": self._tokens(sc["pap"], sc["form"], sc.get("at"))},
            "entry": self.d.lookup(sc["form"]),
            "mastery": round(li.mastery, 2), "mastered": li.mastered,
            "next_due": li.next_due.isoformat() if li.next_due else None,
            "can_claim": sc["type"] == "meaning" and not success,
        }

    def _spacing(self, learner: Learner, item_id: str) -> str:
        """A word that sits well can stay away longer: 3, 7 and 16 days instead of 2, 4 and 8. One that slipped comes back sooner."""
        li = self.profile.get(learner, item_id, create=False)
        return "long" if li and li.mastery >= SITS_WELL else "short"

    def _record(self, learner: Learner, ep: Episode, credit: float, success: bool):
        sc = ep.scene
        li = self.profile.record(learner, ep.item_id, credit=credit, context=f"offline:{sc['type']}", rungs=ep.max_rung,
                                 spacing=self._spacing(learner, ep.item_id), success=success)
        skill = "writing" if sc["type"] == "gap" else "reading"
        self.profile.update_skill(learner, skill, {"used_target_correctly": success, "verdict": "correct" if success else "wrong"})
        self.profile.update_level(learner, self.pack)
        sess = self.db.get(StudySession, ep.session_id)
        if sess:
            sess.ended_at = utcnow()
        return li
