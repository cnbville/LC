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
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import Episode, Learner, StudySession, utcnow
from ..dictionary import Dictionary, Sentence, words_of
from ..langpack import Item, LanguagePack, _bare
from .profile import Profile, puzzle_credit

SESSION_GAP = timedelta(minutes=20)  # a pause longer than this starts a new offline session
OPTIONS_CREDIT = 0.2  # picking from a list never counts as knowing it
CLAIM_CREDIT = 0.4  # "I meant that" after seeing the answer

_EN_STEM = re.compile(r"(ing|ed|es|s|ly)$")
_STOP = {"the", "a", "an", "to", "of", "be", "is", "are", "and", "or", "in", "on", "for", "it", "as", "at", "by",
         "with", "do", "does", "something", "someone", "thing", "one", "also", "e", "g", "eg", "etc", "very", "not"}


def _stem(w: str) -> str:
    w = w.lower()
    return _EN_STEM.sub("", w) if len(w) > 4 else w


def _content_words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-zà-ÿ]+", text.lower()) if w not in _STOP}


class OfflinePractice:
    def __init__(self, db: Session, pack: LanguagePack, dictionary: Dictionary, settings: Settings, rng: random.Random | None = None):
        self.db = db
        self.pack = pack
        self.d = dictionary
        self.s = settings
        self.profile = Profile(db, settings)
        self.rng = rng or random.Random()

    # ------------------------------------------------------------------ choosing what comes next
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
        if it.kind == "pattern" or "+" in it.form:
            return []
        f = it.form.lower().strip(" ?!.")
        if "..." in f:
            return []
        sep = r"[/,]" if it.kind == "word" else r"/"
        return [p.strip(" ?!.") for p in re.split(sep, f) if p.strip(" ?!.")]

    def _known(self, learner: Learner) -> set[str]:
        out: set[str] = set()
        for li in self.profile.usable(learner):
            it = self.pack.items.get(li.item_id)
            if it:
                out.update(w for f in self._forms(it) for w in words_of(f))
        return out

    def _practisable(self, it: Item) -> bool:
        """The item has a written form that turns up in at least one sentence of the bank."""
        cache = self.d.__dict__.setdefault("_practisable", {})
        if it.id not in cache:
            cache[it.id] = any(self._sentences_for(f) for f in self._forms(it))
        return cache[it.id]

    def _sentences_for(self, form: str) -> list[Sentence]:
        if " " in form:
            pat = re.compile(rf"(?<!\w){re.escape(form)}(?!\w)")
            ws = words_of(form)
            pool = set(self.d.sentence_index.get(ws[0], [])) if ws else set()
            for w in ws[1:]:
                pool &= set(self.d.sentence_index.get(w, []))
            return [self.d.sentences[i] for i in sorted(pool) if pat.search(self.d.sentences[i].pap.lower())]
        idx = self.d.sentence_index.get(form, []) + self.d.sentence_index.get(form + "nan", [])
        return [self.d.sentences[i] for i in sorted(set(idx))]

    def _recent_targets(self, learner: Learner, n: int = 6) -> list[str]:
        rows = self.db.scalars(
            select(Episode.item_id).where(Episode.learner_id == learner.id, Episode.kind == "offline")
            .order_by(Episode.id.desc()).limit(n)
        ).all()
        return list(rows)

    def _candidates(self, learner: Learner) -> tuple[list[str], list[str], list[str]]:
        due = [li.item_id for li in self.profile.due(learner) if li.item_id in self.pack.items]
        offset = self.profile.difficulty_offset(learner)
        ceiling = max(1, int(learner.level or 0) + 1 + offset)
        seen = {li.item_id for li in self.profile.all(learner)}
        ready = {li.item_id for li in self.profile.usable(learner)}
        new = []
        for it in self.pack.items_by_difficulty():
            if it.difficulty > ceiling and len(new) >= 4:  # past the ceiling only when the level is used up
                break
            # Patterns and words with no sentence here can only be taught by the tutor; they don't block offline.
            needs = [r for r in it.requires if self._practisable(self.pack.items[r])]
            if it.id not in seen and all(r in ready for r in needs) and self._practisable(it):
                new.append(it.id)
            if len(new) >= 12:
                break
        # Words met but not landed yet (failed, or needed many hints): another sentence, before they are due.
        shaky = [li.item_id for li in sorted(self.profile.all(learner), key=lambda x: x.mastery)
                 if li.item_id in self.pack.items and li.item_id not in due and li.mastery < 0.25 and not li.assumed_from_placement]
        return due, new, shaky

    def next_task(self, learner: Learner, kind: str | None = None) -> dict:
        due, new, shaky = self._candidates(learner)
        recent = set(self._recent_targets(learner))
        order = [i for i in due if i not in recent] + [i for i in new if i not in recent]
        if self.rng.random() < 0.4 and new:
            order = [i for i in new if i not in recent] + order
        order += [i for i in shaky if i not in recent] + [i for i in due + new + shaky if i in recent]
        known = self._known(learner)
        for item_id in dict.fromkeys(order):
            task = self._build(learner, self.pack.items[item_id], known, kind, is_new=item_id in new)
            if task:
                return task
        return {"task": None, "message": "Nothing to practise right now: every word at your level is learned and nothing is due. "
                "Read something in the Reader, or come back tomorrow for the checks."}

    def _pick_sentence(self, form: str, known: set[str], need_en: bool, exclude: set[str] = frozenset(),
                       level: float = 0) -> Sentence | None:
        sents = [s for s in self._sentences_for(form) if s.id not in exclude and (s.en or not need_en)]
        if not sents:
            return None
        target_len = 7 + 2 * min(level, 6)  # beginners get short sentences, so the context stays small

        def cost(s: Sentence) -> float:
            unknown = sum(1 for w in s.words if w not in known and (w not in self.d.entries or self.d.entries[w].count < 3000))
            return unknown / max(1, len(s.words)) + 0.04 * max(0, len(s.words) - target_len) + self.rng.random() * 0.05

        return min(sents, key=cost)

    def _cue(self, it: Item, s: Sentence) -> str | None:
        """An English word from the translation that stands for the item, so "which word means X" is fair."""
        if not s.en:
            return None
        en_words = re.findall(r"[A-Za-z']+", s.en)
        gloss = it.gloss.split("(")[0]
        for part in re.split(r"[;,/]", gloss):
            words = [w for w in re.findall(r"[a-z']+", part.lower()) if w not in _STOP]
            if len(words) != 1:
                continue
            g = words[0]
            for w in en_words:
                lw = w.lower()
                if lw == g or (len(g) > 3 and (lw.startswith(g) and len(lw) - len(g) <= 3)):
                    return w
        return None

    def _build(self, learner: Learner, it: Item, known: set[str], kind: str | None, is_new: bool) -> dict | None:
        li = self.profile.get(learner, it.id, create=False)
        done_kinds = {c.split(":", 1)[1] for c in (li.contexts if li else []) if c.startswith("offline:")}
        for form in self._forms(it):
            kinds = [kind] if kind else self._kind_order(learner, is_new, done_kinds)
            for k in kinds:
                s = self._pick_sentence(form, known, need_en=(k == "spot"), level=learner.level or 0)
                if not s:
                    continue
                if k == "spot" and not self._cue(it, s):
                    alt = [x for x in self._sentences_for(form) if x.en and self._cue(it, x)]
                    if not alt:
                        continue
                    s = min(alt, key=lambda x: len(x.words))
                return self._create(learner, it, form, s, k)
        return None

    def _kind_order(self, learner: Learner, is_new: bool, done: set[str]) -> list[str]:
        if is_new:
            # Beginners get the translation half the time; later mostly the sentence alone.
            spot_first = self.rng.random() < (0.5 if (learner.level or 0) < 4 else 0.2)
            base = ["spot", "meaning"] if spot_first else ["meaning", "spot"]
        else:
            base = ["gap", "meaning", "spot"]
            fresh = [k for k in base if k not in done]  # a new kind of use counts as a new context
            base = fresh + [k for k in base if k in done]
        return base

    def _create(self, learner: Learner, it: Item, form: str, s: Sentence, kind: str) -> dict:
        ss = self._session(learner)
        tokens = self._tokens(s.pap, form)
        scene = {"type": kind, "form": form, "sentence": s.id, "pap": s.pap, "en": s.en, "source": s.origin,
                 "cue": self._cue(it, s) if kind == "spot" else None, "tries": 0, "answered": False}
        ep = Episode(session_id=ss.id, learner_id=learner.id, item_id=it.id, kind="offline", step=kind, scene=scene)
        self.db.add(ep)
        self.db.flush()
        return {"task": self._public(ep, tokens)}

    def _tokens(self, text: str, form: str) -> list[dict]:
        """Tokens of the sentence, with the target's tokens marked, for display."""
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

    def _is_form(self, tok: str, form: str) -> bool:
        w = tok.lower().replace("’", "'")
        if w == form or w == form + "nan":
            return True
        return form[-1:] in "aei" and w == form[:-1] + {"a": "á", "e": "é", "i": "í"}[form[-1]]

    def _public(self, ep: Episode, tokens: list[dict] | None = None) -> dict:
        sc = ep.scene
        it = self.pack.items[ep.item_id]
        tokens = tokens or self._tokens(sc["pap"], sc["form"])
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
            clue = f"It means: {it.gloss}"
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
            s2 = self._pick_sentence(sc["form"], self._known(learner), need_en=False, exclude={sc["sentence"]},
                                     level=learner.level or 0)
            if s2:
                out["sentence"] = {"tokens": self._tokens(s2.pap, sc["form"]), "source": s2.origin}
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
            out["options"] = self._options(it, sc["type"])
            sc["options"] = out["options"]
            out["text"] = "Pick one."
        elif step == "reveal":
            out.update(self._reveal(learner, ep, sc, credit=0.0, success=False))
            sc = dict(ep.scene)
        ep.scene = sc
        self.db.flush()
        return {"hint": out}

    def _options(self, it: Item, kind: str) -> list[str]:
        pool = [o for o in self.pack.items.values() if o.id != it.id and o.kind == it.kind and abs(o.difficulty - it.difficulty) <= 2]
        picks = self.rng.sample(pool, min(3, len(pool)))
        if kind == "gap":
            opts = [self._forms(o)[0] if self._forms(o) else o.form for o in picks] + [self._forms(it)[0]]
        else:
            opts = [o.gloss for o in picks] + [it.gloss]
        self.rng.shuffle(opts)
        return opts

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
            right = option in (it.gloss, sc["form"])
            if right:
                return self._reveal(learner, ep, sc, credit=OPTIONS_CREDIT, success=False, verdict="right_with_options")
        elif sc["type"] == "spot":
            key, _ = self.d.resolve(token or "")
            right = (token or "").lower() in sc["form"].split() or self._is_form(token or "", sc["form"]) or (key == sc["form"])
        elif sc["type"] == "meaning":
            right = self._meaning_matches(it, answer or "")
        elif sc["type"] == "gap":
            a = (answer or "").strip().lower().strip(".!?")
            right = a == sc["form"] or self._is_form(a, sc["form"])
            if not right and _bare(a) == _bare(sc["form"]):
                right, note = True, f"Right word. Written with its accents it's “{sc['form']}”."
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
            return self._reveal(learner, ep, sc, credit=0.0, success=False, verdict="wrong")
        ep.scene = sc
        self.db.flush()
        return {"done": False, "verdict": "not_yet", "tries": sc["tries"],
                "text": {"spot": "Not that one. Look at where the English word sits in its sentence.",
                         "meaning": "Not quite. What would make sense in that sentence? A hint can help.",
                         "gap": "Not that word. Check the English again, or take a hint."}[sc["type"]]}

    def _meaning_matches(self, it: Item, answer: str) -> bool:
        if not answer.strip():
            return False
        # Little words like "at" or "a" are stop words: an answer that is one of the gloss's parts counts as it is.
        parts = {p.strip() for p in re.split(r"[,;/]", re.sub(r"\(.*?\)", "", it.gloss.lower())) if p.strip()}
        if answer.strip().lower().strip(".!? ") in parts:
            return True
        words = set(re.findall(r"[a-z']+", answer.lower()))
        if any(p in words for p in parts if " " not in p) and len(words) <= 3:
            return True
        want = _content_words(it.gloss)
        e = self.d.entries.get(self._forms(it)[0]) if self._forms(it) else None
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
            "answer": {"form": it.form, "gloss": it.gloss, "word": sc["form"]},
            "full": {"pap": sc["pap"], "en": sc["en"], "source": sc["source"], "tokens": self._tokens(sc["pap"], sc["form"])},
            "entry": self.d.lookup(sc["form"]),
            "mastery": round(li.mastery, 2), "mastered": li.mastered,
            "next_due": li.next_due.isoformat() if li.next_due else None,
            "can_claim": sc["type"] == "meaning" and not success,
        }

    def _record(self, learner: Learner, ep: Episode, credit: float, success: bool):
        sc = ep.scene
        li = self.profile.record(learner, ep.item_id, credit=credit, context=f"offline:{sc['type']}", rungs=ep.max_rung,
                                 spacing="short", success=success)
        skill = "writing" if sc["type"] == "gap" else "reading"
        self.profile.update_skill(learner, skill, {"used_target_correctly": success, "verdict": "correct" if success else "wrong"})
        self.profile.update_level(learner, self.pack)
        sess = self.db.get(StudySession, ep.session_id)
        if sess:
            sess.ended_at = utcnow()
        return li
