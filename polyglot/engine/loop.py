"""The teaching loop. Every new item goes through the same six steps:

1. pick a target  2. put it in a real scene (everything else known)  3. the learner works it
out and says how they know  4. the hint ladder only if stuck (the rung reached is the
measurement)  5. the learner uses it with a character  6. a delayed check days later, in a
new scene, which is also the reward signal for the strategy learner.

The engine owns the state machine and the scoring; the model plays the tutor inside it.
"""

from __future__ import annotations

import json
import logging
import random
from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..adapters.llm import LLM, LLMResult
from ..config import Settings
from ..db import ContentItem, Episode, Learner, LearnerText, StudySession, Turn, utcnow
from ..dictionary import load_dictionary
from ..langpack import LanguagePack
from . import prompts
from .lint import Lint
from .placement import Placement
from .profile import CREDIT, Profile, puzzle_credit
from .strategy import StrategyLearner

log = logging.getLogger(__name__)

HINT_TOKEN = "[hint]"
SUCCESS = {"correct", "partial"}
CHECKS_PER_NEW = 3  # how many due checks replace one new item when checks pile up
GUESSES_CHECKED = 5  # words the level test takes for known that are asked about in one session
HISTORY_MESSAGES = 40  # recent API messages kept in context, at least
HISTORY_STEP = 20  # older ones go this many at a time: the calls in between start the same, so the cache holds


def _papiamentu(scene: dict) -> list[str]:
    """The Papiamentu lines of a scene, including the transfer line that is shown later. The use
    prompt is left out: for beginners it can be partly in the support language."""
    return [*scene.get("papiamentu_lines", []), scene.get("transfer_line", "")]


@dataclass
class TutorReply:
    messages: list[str]
    session_id: int
    episode_id: int | None
    step: str
    session_over: bool = False
    break_offered: bool = False
    more: bool = False  # the next scene is still to be written: ask for it with next_scene()
    spelling_flags: list[dict] = field(default_factory=list)
    kind: str = ""  # new | check | probe, for the current episode
    hint_rung: int = 0
    finished_item: dict | None = None  # revealed only once an item is done


class Tutor:
    def __init__(
        self,
        db: Session,
        llm: LLM,
        pack: LanguagePack,
        settings: Settings,
        rng: random.Random | None = None,
    ):
        self.db = db
        self.llm = llm
        self.pack = pack
        self.s = settings
        self.rng = rng or random.Random()
        self.profile = Profile(db, settings)
        self.strategy = StrategyLearner(db, settings, self.rng)
        self.placement = Placement(pack, settings)
        self.lint = Lint(load_dictionary(settings.language_pack))

    # ------------------------------------------------------------------ sessions
    def start_session(self, learner: Learner, overrides: dict | None = None) -> TutorReply:
        open_sessions = self.db.scalars(
            select(StudySession).where(StudySession.learner_id == learner.id, StudySession.ended_at.is_(None))
        ).all()
        for s in open_sessions:
            self._close(s, abandoned=True)

        learner.placed = self.profile.knows_level(learner)
        mode = "lesson" if learner.placed else "placement"
        sess = StudySession(learner_id=learner.id, mode=mode)
        self.db.add(sess)
        self.db.flush()
        sess.dial_settings = self.strategy.choose(learner, "session", overrides)
        if mode == "placement":
            self.placement.start(learner)
        else:
            sess.planned_items = self._plan(learner, sess)
        sess.system_prompt = prompts.build_system_prompt(
            self.pack,
            learner_name=learner.name,
            support_language=learner.support_language,
            level=learner.level,
            interests=learner.interests,
            known_forms=self._known_forms(learner),
            teaching_notes=self._notes(learner),
            session_dials=sess.dial_settings,
        )
        ep = self._next_episode(learner, sess)
        msgs, flags = ([], []) if ep is None else self._compose(learner, sess, ep)
        if ep is None:
            msgs = [self._nothing_to_do_message(learner)]
        self.db.commit()
        return TutorReply(
            msgs, sess.id, ep.id if ep else None, ep.step if ep else "done", ep is None,
            spelling_flags=flags, kind=ep.kind if ep else "",
        )

    def end_session(self, sess: StudySession, rating_difficulty: str | None, rating_fun: bool | None) -> None:
        sess.rating_difficulty = rating_difficulty
        sess.rating_fun = rating_fun
        self._close(sess, abandoned=False)
        self.db.commit()

    def _close(self, sess: StudySession, abandoned: bool) -> None:
        if sess.ended_at is None:
            sess.ended_at = utcnow()
        for ep in self.db.scalars(
            select(Episode).where(Episode.session_id == sess.id, Episode.finished.is_(False))
        ):
            ep.finished = True
            ep.finished_at = utcnow()
            ep.outcome = {**ep.outcome, "abandoned": True}

    def _notes(self, learner: Learner) -> str:
        pinned = (learner.preferences or {}).get("pinned_notes", "").strip()
        notes = (learner.teaching_notes or "").strip()
        if pinned:
            return f"Pinned notes from the teacher (always follow):\n{pinned}\n\n{notes}"
        return notes

    # ------------------------------------------------------------------ planning
    def _assumed(self, learner: Learner) -> list[str]:
        """What the level test takes for known and nobody has asked about yet."""
        met = {li.item_id for li in self.profile.all(learner)}
        return [i for i in self.placement.assumed_known(learner) if i not in met]

    def _known_forms(self, learner: Learner) -> list[str]:
        ids = {li.item_id for li in self.profile.usable(learner)} | set(self._assumed(learner))
        return [self.pack.items[i].form for i in sorted(ids) if i in self.pack.items]

    def _learned_now(self, sess: StudySession) -> list[str]:
        """Forms learned in this session. The system prompt is frozen, so its list misses them."""
        eps = self.db.scalars(
            select(Episode).where(Episode.session_id == sess.id, Episode.kind == "new", Episode.finished.is_(True)).order_by(Episode.id)
        )
        return [self.pack.items[e.item_id].form for e in eps if e.outcome.get("success") and e.item_id in self.pack.items]

    def _plan(self, learner: Learner, sess: StudySession) -> list[dict]:
        """New items at the frontier, with the due checks spread between them. A check takes about
        one reply and a new item about four, so when checks pile up, new items make room for them."""
        n_new = int(sess.dial_settings.get("items_per_session", "10"))
        due = [li.item_id for li in self.profile.due(learner) if li.item_id in self.pack.items]
        assumed = self._assumed(learner)
        # A guess of the level test isn't trusted blindly: a few are asked about each time there is room.
        room = max(0, min(GUESSES_CHECKED, n_new - len(due), len(assumed)))
        due += self.rng.sample(assumed, room)
        n_checks = min(len(due), n_new)
        swap = min((len(due) - n_checks) // CHECKS_PER_NEW, n_new - max(1, n_new // 3))
        n_checks += swap * CHECKS_PER_NEW
        n_new -= swap

        offset = self.profile.difficulty_offset(learner)
        ceiling = max(1, learner.level + 1 + offset)
        seen = {li.item_id for li in self.profile.all(learner)} | set(assumed)
        ready = {li.item_id for li in self.profile.usable(learner)} | set(assumed)
        new: list[str] = []
        for it in self.pack.items_by_difficulty():
            if len(new) == n_new:
                break
            # Easiest first, so going past the ceiling only happens when the level is used up.
            # Someone who is struggling gets a shorter session instead of harder items.
            if it.difficulty > ceiling and offset < 0 and new:
                break
            if it.id not in seen and all(r in ready for r in it.requires):
                new.append(it.id)
                ready.add(it.id)  # a later item in this session may build on it

        plan: list[dict] = []
        checks = due[:n_checks]
        for i, item_id in enumerate(new):
            upto = -(-len(checks) * (i + 1) // len(new))  # rounded up, so checks lean early
            plan += [{"item": c, "kind": "check"} for c in checks[len(plan) - i : upto]]
            plan.append({"item": item_id, "kind": "new"})
        return plan or [{"item": c, "kind": "check"} for c in checks]

    def _next_episode(self, learner: Learner, sess: StudySession) -> Episode | None:
        if sess.mode == "placement":
            if learner.placed:
                return None
            item_id = self.placement.probe_item(learner)
            ep = Episode(session_id=sess.id, learner_id=learner.id, item_id=item_id, kind="probe", step="probe")
            self.db.add(ep)
            self.db.flush()
            return ep
        done = {
            (e.item_id, e.kind)
            for e in self.db.scalars(select(Episode).where(Episode.session_id == sess.id))
        }
        ready = {li.item_id for li in self.profile.usable(learner)} | set(self._assumed(learner))
        for p in sess.planned_items:
            if (p["item"], p["kind"]) in done:
                continue
            if p["kind"] == "new" and not all(r in ready for r in self.pack.item(p["item"]).requires):
                continue  # it builds on something that did not land today; it comes back later
            origin = None
            if p["kind"] == "check":
                origin = self.db.scalars(
                    select(Episode)
                    .where(Episode.learner_id == learner.id, Episode.item_id == p["item"], Episode.kind == "new")
                    .order_by(Episode.id.desc())
                ).first()
            ep = Episode(
                session_id=sess.id,
                learner_id=learner.id,
                item_id=p["item"],
                kind=p["kind"],
                step="check" if p["kind"] == "check" else "gist",
                origin_episode_id=origin.id if origin else None,
            )
            ep.dial_settings = self.strategy.choose(learner, "episode", self._learner_overrides(learner))
            self.db.add(ep)
            self.db.flush()
            return ep
        return None

    def _learner_overrides(self, learner: Learner) -> dict:
        """Learner wishes ('more songs') override the experiment."""
        return dict((learner.preferences or {}).get("overrides", {}))

    def _pick_content(self, item_form: str, presentation: str) -> dict | None:
        if presentation not in ("song", "clip"):
            return None
        rows = self.db.scalars(select(ContentItem).where(ContentItem.kind == presentation)).all()
        key = item_form.split(" ")[0].strip("?").lower()
        matches = [r for r in rows if f" {key} " in f" {r.text.lower()} "]
        if not matches:
            return None
        r = self.rng.choice(matches)
        return {"title": r.title, "kind": r.kind, "url": r.url, "text": r.text}

    def _own_text(self, learner: Learner, sess: StudySession) -> LearnerText | None:
        """Something from the Write page to set a scene in, if the learner lets the tutor read it. About every other
        scene, and no text twice in one session."""
        if not (learner.preferences or {}).get("tutor_reads_texts") or self.rng.random() < 0.4:
            return None
        seen = {(e.scene or {}).get("own_text") for e in self.db.scalars(select(Episode).where(Episode.session_id == sess.id))}
        rows = self.db.scalars(select(LearnerText).where(LearnerText.learner_id == learner.id).order_by(LearnerText.id.desc()).limit(12)).all()
        fresh = [t for t in rows if t.id not in seen and (t.sentences or 0) >= 2]
        return self.rng.choice(fresh) if fresh else None

    # ------------------------------------------------------------------ model calls
    def _history(self, sess: StudySession) -> list[dict]:
        extra = max(0, len(sess.transcript) - HISTORY_MESSAGES)
        msgs = list(sess.transcript)[extra - extra % HISTORY_STEP :]
        while msgs and msgs[0]["role"] != "user":
            msgs = msgs[1:]
        return msgs

    def _call(self, sess: StudySession, user_text: str, schema: dict) -> LLMResult:
        messages = self._history(sess) + [{"role": "user", "content": user_text}]
        result = self.llm.generate_json(system=sess.system_prompt, messages=messages, schema=schema)
        sess.transcript = list(sess.transcript) + [
            {"role": "user", "content": user_text},
            {"role": "assistant", "content": json.dumps(result.data, ensure_ascii=False)},
        ]
        sess.cost_usd = (sess.cost_usd or 0.0) + result.cost_usd
        return result

    def _gate(self, data: dict) -> tuple[str, list[dict]]:
        """Spelling gate: auto-fix Aruban forms and missing accents in the Papiamentu lines of the
        shown message (never in the support language around them), flag the rest."""
        lines = data.get("papiamentu_lines", [])
        flags = self.pack.spelling_flags(" \n".join(lines))
        msg = data.get("message", "")
        if any(f["suggest"] for f in flags):
            msg = self.pack.autocorrect_lines(msg, lines)
        return msg, flags

    def _compose(self, learner: Learner, sess: StudySession, ep: Episode) -> tuple[list[str], list[dict]]:
        item = self.pack.item(ep.item_id)
        pres = ep.dial_settings.get("presentation", "character_chat")
        content = self._pick_content(item.form, pres)
        if pres in ("song", "clip") and content is None:
            # No real material for this item yet: never fake a song or clip. Log what was used.
            pres = "character_chat"
            ep.dial_settings = {**ep.dial_settings, "presentation": pres, "presentation_wanted": ep.dial_settings.get("presentation")}
        own = self._own_text(learner, sess) if content is None and ep.kind != "probe" else None
        li = self.profile.get(learner, item.id, create=False)
        instruction = prompts.compose_instruction(
            kind=ep.kind,
            target_form=item.form,
            target_gloss=item.gloss,
            dials=ep.dial_settings,
            content=content,
            learned_now=self._learned_now(sess),
            grammar_tag=self.profile.grammar_due(li) if li else None,
            placement_level=self.placement.current_level(learner) if ep.kind == "probe" else None,
            real_example=item.example,
            own_text=own.text if own else "",
        )
        res = self._call(sess, instruction, prompts.SCENE_SCHEMA)
        scene = res.data
        problems = []
        if scene.get("unknown_words_besides_target") and ep.kind == "new":
            # An unsolvable scene teaches guessing.
            problems.append(
                "The scene uses words the learner does not know: "
                + ", ".join(scene["unknown_words_besides_target"])
                + ". Rewrite the whole scene so only the target is new (swap or explain those words)."
            )
        invented = [
            f["found"]
            for f in self.pack.spelling_flags(" \n".join(_papiamentu(scene)))
            if not f["suggest"] and f["found"] == f["found"].lower()  # capitalised words are names
        ]
        if invented:
            problems.append(
                "These words are not in the official Curaçao word list and not in common use on Curaçao: "
                + ", ".join(invented)
                + ". Rewrite with words you are sure of."
            )
        slips = [s for line in _papiamentu(scene) for s in self.lint.check(line)]
        if slips:
            problems.append(
                "These parts of the Papiamentu are wrong: "
                + " ".join(f'"{s.said}" should be "{s.better}": {s.why}' if s.better else f'"{s.said}": {s.why}' for s in slips)
            )
        if problems:
            # Ask once for a fix, whatever the number of problems.
            res = self._call(sess, "<engine>" + " ".join(problems) + " Same schema.</engine>", prompts.SCENE_SCHEMA)
            scene = res.data
        msg, flags = self._gate(scene)
        ep.scene = {**scene, "content_title": content["title"] if content else None, **({"own_text": own.id} if own else {})}
        self.db.add(
            Turn(
                episode_id=ep.id, session_id=sess.id, role="tutor", text=msg, step=ep.step,
                assessment={"papiamentu_lines": scene.get("papiamentu_lines", [])},
                spelling_flags=flags, usage=res.usage,
            )
        )
        return [msg], flags

    # ------------------------------------------------------------------ the learner speaks
    def respond(self, learner: Learner, sess: StudySession, text: str) -> TutorReply:
        """Judge what the learner said and answer it. The next scene is a separate step (`more`), so the answer
        is there at once, and a scene that fails can be asked for again without judging the answer twice."""
        ep = self._open_episode(sess)
        if ep is None:
            return TutorReply([self._nothing_to_do_message(learner)], sess.id, None, "done", True)
        if not ep.scene:  # nothing to answer yet
            return self.next_scene(learner, sess)
        forced_stuck = text.strip().lower() == HINT_TOKEN
        self.db.add(Turn(episode_id=ep.id, session_id=sess.id, role="learner", text=text, step=ep.step))

        attempts_here = self._attempts(ep, ep.step)
        next_up, will_offer_break = self._next_up(sess, ep)
        item = self.pack.item(ep.item_id)
        instruction = prompts.turn_instruction(
            step=ep.step,
            episode_kind=ep.kind,
            scene=ep.scene,
            target_form=item.form,
            hint_rung=ep.hint_rung,
            ladder=self.pack.hint_ladder,
            dials=ep.dial_settings,
            attempts_here=attempts_here,
            forced_stuck=forced_stuck,
            next_up=next_up,
        )
        learner_block = "(pressed the hint button)" if forced_stuck else text
        res = self._call(sess, f"<learner>{learner_block}</learner>\n{instruction}", prompts.TURN_SCHEMA)
        a = res.data
        if forced_stuck:
            a["verdict"] = "stuck"
        if a.get("learner_request"):
            self._note_request(learner, a["learner_request"])
        msg, flags = self._gate(a)
        self.db.add(Turn(episode_id=ep.id, session_id=sess.id, role="tutor", text=msg, step=ep.step, assessment=a, spelling_flags=flags, usage=res.usage))

        step_before = ep.step
        finished = self._advance(learner, sess, ep, a)
        if not forced_stuck and a.get("verdict") != "off_task" and step_before != "probe":
            self.profile.update_skill(learner, self._skill(step_before), a)
        messages = [msg]
        session_over = break_offered = more = False
        finished_item = None
        if finished and ep.kind != "probe":
            li = self.profile.get(learner, ep.item_id, create=False)
            finished_item = {
                "form": item.form,
                "gloss": item.gloss,
                "kind": ep.kind,
                "success": bool(ep.outcome.get("success")),
                "credit": round(float(ep.outcome.get("credit", 0.0)), 2),
                "hints": ep.max_rung,
                "mastered": bool(li and li.mastered),
            }
        if finished:
            if will_offer_break and ep.outcome.get("success"):
                sess.last_break_offer = utcnow()
                break_offered = True
            nxt = self._next_episode(learner, sess)
            if nxt is None:
                session_over = True
                if sess.mode == "placement":
                    messages.append(self._after_placement(learner))
            else:
                ep, more = nxt, not break_offered  # after a break, only when the learner wants to go on
        self.db.commit()
        return TutorReply(
            messages, sess.id, ep.id, ep.step, session_over, break_offered, more, flags,
            kind=ep.kind, hint_rung=ep.hint_rung, finished_item=finished_item,
        )

    def _open_episode(self, sess: StudySession) -> Episode | None:
        return self.db.scalars(
            select(Episode).where(Episode.session_id == sess.id, Episode.finished.is_(False)).order_by(Episode.id.desc())
        ).first()

    def next_scene(self, learner: Learner, sess: StudySession) -> TutorReply:
        """Write the scene the session has got to, or show it again if it is there."""
        ep = self._open_episode(sess)
        if ep is None:
            ep = self._next_episode(learner, sess)
        if ep is None:
            return TutorReply([self._nothing_to_do_message(learner)], sess.id, None, "done", True)
        msgs, flags = self._compose(learner, sess, ep) if not ep.scene else ([ep.scene.get("message", "")], [])
        self.db.commit()
        return TutorReply(msgs, sess.id, ep.id, ep.step, spelling_flags=flags, kind=ep.kind, hint_rung=ep.hint_rung)

    @staticmethod
    def _skill(step: str) -> str:
        """Which skill a turn shows: producing the target is writing, understanding the scene is reading."""
        return "writing" if step == "use" else "reading"

    def _attempts(self, ep: Episode, step: str) -> int:
        return len(
            self.db.scalars(
                select(Turn).where(Turn.episode_id == ep.id, Turn.role == "learner", Turn.step == step)
            ).all()
        ) - 1  # the turn just added

    def _next_up(self, sess: StudySession, ep: Episode) -> tuple[str, bool]:
        elapsed = utcnow() - sess.started_at
        last = sess.last_break_offer or sess.started_at
        offer = utcnow() - last >= timedelta(minutes=self.s.break_minutes) and elapsed.total_seconds() > 60
        if offer:
            return ("on a success, add one line saying this is a good moment to stop or take a break, and that they can tap Continue for more.", True)
        return ("end the message there; the next scene follows automatically.", False)

    def _note_request(self, learner: Learner, request: str) -> None:
        r = request.lower()
        mapping = {"song": "song", "music": "song", "clip": "clip", "video": "clip", "story": "story", "stories": "story", "chat": "character_chat"}
        for word, arm in mapping.items():
            if word in r:
                prefs = dict(learner.preferences or {})
                prefs["overrides"] = {**prefs.get("overrides", {}), "presentation": arm}
                learner.preferences = prefs
                break

    # ------------------------------------------------------------------ state machine
    def _advance(self, learner: Learner, sess: StudySession, ep: Episode, a: dict) -> bool:
        verdict = a.get("verdict", "incorrect")
        ok = verdict in SUCCESS
        spacing = sess.dial_settings.get("spacing", "long")
        attempts = self._attempts(ep, ep.step)
        last_rung = len(self.pack.hint_ladder) - 1

        if ep.kind == "probe":
            done = self.placement.update(learner, ep.item_id, ok)
            if ok:  # asked and answered, so it counts like any other right answer
                self.profile.record(learner, ep.item_id, credit=CREDIT["transfer"], context="placement", rungs=0, spacing=spacing, success=True, band=False)
            self._finish(ep, {"success": ok, "credit": 1.0 if ok else 0.0})
            return True

        if ep.kind == "check":
            if ok:
                credit = max(0.2, CREDIT["transfer"] - 0.25 * ep.hint_rung)
                self._score(learner, ep, credit, context=f"check:{ep.dial_settings.get('presentation')}", success=True, spacing=spacing, a=a)
                return self._finish_check(learner, ep, credit)
            if ep.hint_rung >= 2:
                self._score(learner, ep, 0.0, context="check", success=False, spacing=spacing, a=a)
                return self._finish_check(learner, ep, 0.0)
            ep.hint_rung += 1
            ep.max_rung = max(ep.max_rung, ep.hint_rung)
            return False

        if ep.step == "gist":
            if ok or attempts >= 1:
                ep.step = "puzzle"
                ep.outcome = {**ep.outcome, "gist_ok": ok}
            return False

        if ep.step == "puzzle":
            if verdict == "correct" or (verdict == "partial" and attempts >= 1):
                credit = puzzle_credit(ep.hint_rung, bool(a.get("reasoning_shown")))
                ep.outcome = {**ep.outcome, "puzzle_credit": credit, "reasoning_shown": bool(a.get("reasoning_shown")), "rungs": ep.hint_rung}
                ep.step = "transfer"
                return False
            if verdict == "partial":
                return False  # asked "how can you tell?" without spending a rung
            if ep.hint_rung >= last_rung:
                ep.outcome = {**ep.outcome, "puzzle_credit": 0.1, "reasoning_shown": False, "rungs": ep.hint_rung, "answer_given": True}
                ep.step = "transfer"
                return False
            ep.hint_rung += 1
            ep.max_rung = max(ep.max_rung, ep.hint_rung)
            return False

        if ep.step == "transfer":
            if ok or attempts >= 1:
                ep.outcome = {**ep.outcome, "transfer_ok": ok}
                ep.step = "use"
            return False

        if ep.step == "use":
            used = bool(a.get("used_target_correctly"))
            if a.get("error_tag"):
                ep.outcome = {**ep.outcome, "errors": ep.outcome.get("errors", []) + [a["error_tag"]]}
            if used or attempts >= 2:
                self_corrected = used and attempts >= 1
                credit = ep.outcome.get("puzzle_credit", 0.3)
                if ep.outcome.get("transfer_ok"):
                    credit = max(credit, 0.5 * (credit + CREDIT["transfer"]))
                if used:
                    credit = min(1.0, credit + (0.1 if not self_corrected else 0.05))
                else:
                    credit *= 0.6
                ep.outcome = {**ep.outcome, "used": used, "self_corrected": self_corrected}
                self._score(learner, ep, credit, context=f"new:{ep.dial_settings.get('presentation')}", success=used, spacing=spacing, a=a)
                self._finish(ep, {**ep.outcome, "success": used, "credit": credit})
                return True
            return False

        raise ValueError(f"bad step {ep.step}")

    def _score(self, learner, ep, credit, *, context, success, spacing, a) -> None:
        errors = ep.outcome.get("errors", [])
        self.profile.record(
            learner,
            ep.item_id,
            credit=credit,
            context=context,
            rungs=ep.max_rung,
            spacing=spacing,
            success=success,
            error_tag=(a.get("error_tag") or (errors[-1] if errors else None)) or None,
        )
        self.profile.update_level(learner, self.pack)

    def _finish(self, ep: Episode, outcome: dict) -> None:
        ep.outcome = outcome
        ep.finished = True
        ep.finished_at = utcnow()
        ep.step = "done"

    def _finish_check(self, learner: Learner, ep: Episode, credit: float) -> bool:
        self._finish(ep, {"success": credit > 0, "credit": credit, "rungs": ep.max_rung})
        origin = self.db.get(Episode, ep.origin_episode_id) if ep.origin_episode_id else None
        r = self.strategy.credit_check(learner, ep, origin)
        ep.reward = r
        return True

    # ------------------------------------------------------------------ canned lines
    def _after_placement(self, learner: Learner) -> str:
        lvl = learner.level
        if lvl < 1:
            where = "We'll start from the very beginning, all through scenes and stories."
        elif lvl < 4:
            where = "You already know some basics, so we'll build from there."
        else:
            where = "You know quite a bit already. I'll mostly bring in more native material."
        return f"Danki! That gives me a good picture. {where} Start a new session whenever you're ready."

    def _nothing_to_do_message(self, learner: Learner) -> str:
        return "That's everything planned for now. Come back tomorrow for new scenes and a few surprises from earlier."
