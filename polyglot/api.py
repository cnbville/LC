"""HTTP API and static web app. Run:  uvicorn polyglot.api:app --reload"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AfterValidator, BaseModel, Field, RootModel
from sqlalchemy import func, select

from . import repair
from .adapters.llm import LLM, LLMError, make_llm
from .config import Settings, settings as default_settings
from .db import ContentItem, Episode, Learner, LearnerText, LessonRun, StudySession, Turn, make_session_factory, utcnow
from .dictionary import apostrophes, load_dictionary
from .engine.course import load_course
from .engine.desk import Desk
from .engine.grammar_map import GrammarMap
from .engine.lab import Lab
from .engine.lesson import Path as CoursePath
from .engine.loop import HINT_TOKEN, Tutor, TutorReply
from .engine.offline import OfflinePractice
from .engine.profile import Profile
from .engine.proof import Proof
from .engine.readings import Library, load_readings
from .engine.story import load_story
from .engine.strategy import StrategyLearner
from .engine.week import Week
from .langpack import load_pack
from .review import REVIEW_EFFORT, write_notes
from .spend import Metered, Purse
from .trouble import TROUBLE, explain

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent / "web"


Typed = Annotated[str, AfterValidator(apostrophes)]  # Papiamentu as it comes from the keyboard


class NewLearner(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    support_language: str = "en"
    interests: list[str] = []


class LearnerPatch(BaseModel):
    support_language: str | None = None
    interests: list[str] | None = None
    teaching_notes: str | None = None
    pinned_notes: str | None = None
    overrides: dict | None = None
    daily_xp: int | None = Field(default=None, ge=10, le=200)
    tutor_reads_texts: bool | None = None  # the tutor may set its scenes in what the learner wrote


class Drafts(RootModel[dict[Annotated[str, Field(max_length=60)], Annotated[str, Field(max_length=8000)]]]):
    """Unsaved texts by question ("q" and its id) or saved text ("t" and its id); "last" says which one was open."""


class StartLesson(BaseModel):
    node: str = Field(min_length=1, max_length=60)
    fresh: bool = False  # from the first question, also when this step was left halfway


class LessonAnswer(BaseModel):
    answer: Typed | None = Field(default=None, max_length=500)
    token: str | None = Field(default=None, max_length=80)
    option: str | None = Field(default=None, max_length=300)
    order: list[str] | None = Field(default=None, max_length=40)


class LabChoice(BaseModel):
    """The parts picked in the sentence lab, and what they were before the last change."""
    now: dict
    before: dict | None = None


class Say(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class EndSession(BaseModel):
    difficulty: str | None = Field(default=None, pattern="^(too_easy|about_right|too_hard)$")
    fun: bool | None = None


class TutorSettings(BaseModel):
    monthly_limit_usd: float = Field(ge=0, le=1000)  # 0 = no limit


class OfflineAnswer(BaseModel):
    answer: Typed | None = Field(default=None, max_length=500)
    token: str | None = Field(default=None, max_length=80)
    option: str | None = Field(default=None, max_length=300)


class ReadText(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)
    learner_id: int | None = None


class DeskText(BaseModel):
    text: Typed = Field(max_length=8000)
    prompt: str = Field(default="", max_length=40)
    done: bool = False  # nothing is being typed any more: look at the last sentence too
    id: int | None = None  # a text kept before, to change


class TurnAnswer(BaseModel):
    n: int = Field(ge=0, le=20)
    answer: Typed = Field(default="", max_length=500)


class Pick(BaseModel):
    n: int = Field(ge=0, le=50)
    option: str = Field(max_length=300)


class Picks(BaseModel):
    picks: list[str] = Field(max_length=50)
    seconds: int = Field(default=0, ge=0)


class SavedWord(BaseModel):
    word: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=300)


class NewContent(BaseModel):
    title: str
    kind: str = Field(pattern="^(song|clip|story|news)$")
    url: str = ""
    text: str = Field(min_length=1)
    tags: list[str] = []


def reply_json(r: TutorReply) -> dict:
    return {
        "messages": r.messages,
        "session_id": r.session_id,
        "episode_id": r.episode_id,
        "step": r.step,
        "session_over": r.session_over,
        "break_offered": r.break_offered,
        "more": r.more,
        "spelling_flags": r.spelling_flags,
        "kind": r.kind,
        "hint_rung": r.hint_rung,
        "finished_item": r.finished_item,
    }


def create_app(cfg: Settings | None = None, llm: LLM | None = None) -> FastAPI:
    cfg = cfg or default_settings
    pack = load_pack(cfg.language_pack)
    # Build the course path in the background so the first screen doesn't wait for it.
    import threading

    threading.Thread(target=lambda: load_course(cfg.language_pack), daemon=True).start()
    SessionLocal = make_session_factory(cfg.database_url)
    repair.run(SessionLocal, cfg.language_pack)
    state = {"llm": llm}

    def get_llm() -> LLM:
        if state["llm"] is None:
            state["llm"] = make_llm(cfg.llm_provider, cfg.live_model, cfg.live_effort)
        return state["llm"]

    def db():
        with SessionLocal() as s:
            yield s

    def auth(x_access_token: str | None = Header(default=None), token: str | None = Query(default=None)):
        if cfg.access_token and (x_access_token or token) != cfg.access_token:
            raise HTTPException(401, "access token required")

    app = FastAPI(title="Interactive Polyglot", dependencies=[Depends(auth)])

    def learner_or_404(s, learner_id: int) -> Learner:
        lr = s.get(Learner, learner_id)
        if not lr:
            raise HTTPException(404, "no such learner")
        return lr

    def session_or_404(s, session_id: int) -> StudySession:
        ss = s.get(StudySession, session_id)
        if not ss:
            raise HTTPException(404, "no such session")
        return ss

    @contextmanager
    def live(s, what: str = "tutor", llm: LLM | None = None):
        """Use the live model: not past the month's limit, with every call's cost written down (a failed one too),
        and with a failure undone and explained in words the learner can act on."""
        purse, meter = Purse(s, cfg), Metered(llm or get_llm())
        try:
            purse.check()
            yield meter
        except LLMError as e:
            s.rollback()
            log.warning("model call failed: %s", e)
            said = explain(e.kind, e.detail, model=e.model or cfg.live_model, **purse.month())
            raise HTTPException(TROUBLE.get(e.kind, TROUBLE["request"]).status, said) from e
        except BaseException:
            s.rollback()
            raise
        finally:
            purse.add(meter.calls, what)
            s.commit()

    def dictionary():
        return load_dictionary(cfg.language_pack)

    @app.get("/api/health")
    def health():
        return {"ok": True, "provider": cfg.llm_provider, "live_model": cfg.live_model, "language": pack.name,
                "offline": dictionary().stats()}

    @app.get("/api/tutor")
    def tutor_status(s=Depends(db)):
        """Is the live tutor ready, and what has it cost this month?"""
        connected = get_llm().ready()
        return {"provider": cfg.llm_provider, "model": cfg.live_model, "connected": connected,
                "trouble": None if connected else explain("sign_in"), "month": Purse(s, cfg).month()}

    @app.patch("/api/tutor")
    def tutor_settings(body: TutorSettings, s=Depends(db)):
        purse = Purse(s, cfg)
        purse.limit = body.monthly_limit_usd
        s.commit()
        return purse.month()

    @app.get("/api/learners")
    def list_learners(s=Depends(db)):
        p, everyone = course_path(s), list(s.scalars(select(Learner)))
        opened = {lr.id: (lr.preferences or {}).get("opened_at", "") for lr in everyone}
        if any(opened.values()):
            last = max(opened, key=opened.get)
        else:  # nobody since this is kept: the only one there is, or who had the latest session
            last = everyone[0].id if len(everyone) == 1 else s.scalar(select(StudySession.learner_id).order_by(StudySession.id.desc()).limit(1))
        return [{"id": lr.id, "name": lr.name, "placed": lr.placed, "level": lr.level, "place": p.place(lr), "last": lr.id == last} for lr in everyone]

    @app.post("/api/learners")
    def create_learner(body: NewLearner, s=Depends(db)):
        if body.support_language not in pack.support_languages:
            raise HTTPException(400, f"support_language must be one of {list(pack.support_languages)}")
        if s.scalars(select(Learner).where(Learner.name == body.name)).first():
            raise HTTPException(409, "There is already a learner with that name. Pick them from the list, or use another name.")
        lr = Learner(name=body.name, support_language=body.support_language, interests=body.interests)
        s.add(lr)
        s.commit()
        return {"id": lr.id, "name": lr.name}

    @app.patch("/api/learners/{learner_id}")
    def patch_learner(learner_id: int, body: LearnerPatch, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        if body.support_language is not None:
            if body.support_language not in pack.support_languages:
                raise HTTPException(400, "unknown support language")
            lr.support_language = body.support_language
        if body.interests is not None:
            lr.interests = body.interests
        if body.teaching_notes is not None:
            lr.teaching_notes = body.teaching_notes
        prefs = dict(lr.preferences or {})
        if body.pinned_notes is not None:
            prefs["pinned_notes"] = body.pinned_notes
        if body.overrides is not None:
            prefs["overrides"] = body.overrides
        if body.daily_xp is not None:
            prefs["daily_xp"] = body.daily_xp
        if body.tutor_reads_texts is not None:
            prefs["tutor_reads_texts"] = body.tutor_reads_texts
        lr.preferences = prefs
        s.commit()
        return {"ok": True}

    @app.get("/api/learners/{learner_id}/profile")
    def profile(learner_id: int, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        p = Profile(s, cfg)
        items = []
        for li in sorted(p.all(lr), key=lambda x: -x.mastery):
            it = pack.items.get(li.item_id)
            items.append(
                {
                    "item": li.item_id,
                    "form": it.form if it else li.item_id,
                    "gloss": it.gloss if it else "",
                    "pattern": bool(it and it.kind == "pattern"),
                    "mastery": round(li.mastery, 2),
                    "mastered": li.mastered,
                    "contexts": li.contexts,
                    "next_due": li.next_due.isoformat() if li.next_due else None,
                    "hints_recent": li.hint_history[:3],
                    "from_placement": li.assumed_from_placement,
                }
            )
        sessions = s.scalars(select(StudySession).where(StudySession.learner_id == lr.id)).all()
        last = s.scalars(select(Episode.item_id).where(Episode.learner_id == lr.id).group_by(Episode.item_id).order_by(func.max(Episode.id).desc()).limit(6))
        out = {
            "recent": list(last),  # the last words and patterns worked on, in a lesson, in practice or with the tutor
            "name": lr.name,
            "level": lr.level,
            "placed": p.knows_level(lr),
            "support_language": lr.support_language,
            "interests": lr.interests,
            "success_rate": p.success_rate(lr),
            "skills": lr.skills,
            "hint_dependence": p.hint_dependence(lr),
            "teaching_notes": lr.teaching_notes,
            "pinned_notes": (lr.preferences or {}).get("pinned_notes", ""),
            "overrides": (lr.preferences or {}).get("overrides", {}),
            "items": items,
            "strategy": StrategyLearner(s, cfg).summary(lr),
            "sessions": len(sessions),
            "tutor_sessions": sum(1 for x in sessions if x.mode not in ("path", "offline", "placement")),
            "due_count": len(p.due(lr)),
            "mastered_count": sum(1 for i in items if i["mastered"]),
            "in_progress_count": sum(1 for i in items if not i["mastered"] and i["mastery"] > 0),
            "minutes_total": round(sum(((x.ended_at or x.started_at) - x.started_at).total_seconds() for x in sessions) / 60),
            "model_cost_usd": round(sum(x.cost_usd or 0 for x in sessions), 4),
        }
        s.commit()
        return out

    @app.post("/api/learners/{learner_id}/notes")
    def new_notes(learner_id: int, s=Depends(db)):
        """Let Claude read this week's tutor sessions and rewrite the teaching notes."""
        lr = learner_or_404(s, learner_id)
        with live(s, "notes", llm or make_llm(cfg.llm_provider, cfg.review_model, REVIEW_EFFORT)) as reviewer:
            notes = write_notes(s, reviewer, lr)
        if notes is None:
            raise HTTPException(409, "No tutor sessions in the last seven days, so there is nothing to learn from yet.")
        return {"teaching_notes": notes}

    @app.post("/api/learners/{learner_id}/sessions")
    def start(learner_id: int, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        with live(s) as llm:
            return reply_json(Tutor(s, llm, pack, cfg).start_session(lr))

    @app.get("/api/learners/{learner_id}/open-session")
    def open_session(learner_id: int, s=Depends(db)):
        """The learner's unfinished session, with its conversation, so the app can pick up after a reload."""
        ss = s.scalars(
            select(StudySession)
            .where(StudySession.learner_id == learner_id, StudySession.ended_at.is_(None), StudySession.mode != "offline")
            .order_by(StudySession.id.desc())
        ).first()
        if not ss:
            return {"session": None}
        turns = s.scalars(select(Turn).where(Turn.session_id == ss.id).order_by(Turn.id)).all()
        ep = s.scalars(
            select(Episode).where(Episode.session_id == ss.id, Episode.finished.is_(False)).order_by(Episode.id.desc())
        ).first()
        return {
            "session": {
                "id": ss.id,
                "mode": ss.mode,
                "started_at": ss.started_at.isoformat(),
                "step": ep.step if ep else "done",
                "kind": ep.kind if ep else "",
                "hint_rung": ep.hint_rung if ep else 0,
                "more": bool(ep and not ep.scene),  # stopped before this scene was written
                "turns": [{"role": t.role, "text": t.text} for t in turns],
            }
        }

    @app.post("/api/sessions/{session_id}/messages")
    def say(session_id: int, body: Say, s=Depends(db)):
        ss = session_or_404(s, session_id)
        if ss.ended_at:
            raise HTTPException(409, "session ended")
        lr = s.get(Learner, ss.learner_id)
        with live(s) as llm:
            return reply_json(Tutor(s, llm, pack, cfg).respond(lr, ss, body.text))

    @app.post("/api/sessions/{session_id}/hint")
    def hint(session_id: int, s=Depends(db)):
        ss = session_or_404(s, session_id)
        lr = s.get(Learner, ss.learner_id)
        with live(s) as llm:
            return reply_json(Tutor(s, llm, pack, cfg).respond(lr, ss, HINT_TOKEN))

    @app.post("/api/sessions/{session_id}/continue")
    def next_scene(session_id: int, s=Depends(db)):
        """The scene that comes next: right after an answer that finished one, or after a break."""
        ss = session_or_404(s, session_id)
        lr = s.get(Learner, ss.learner_id)
        with live(s) as llm:
            return reply_json(Tutor(s, llm, pack, cfg).next_scene(lr, ss))

    @app.post("/api/sessions/{session_id}/end")
    def end(session_id: int, body: EndSession, s=Depends(db)):
        ss = session_or_404(s, session_id)
        Tutor(s, get_llm(), pack, cfg).end_session(ss, body.difficulty, body.fun)
        return {"ok": True, "cost_usd": round(ss.cost_usd or 0, 4)}

    @app.get("/api/content")
    def list_content(s=Depends(db)):
        return [{"id": c.id, "title": c.title, "kind": c.kind, "url": c.url, "tags": c.tags} for c in s.scalars(select(ContentItem))]

    @app.post("/api/content")
    def add_content(body: NewContent, s=Depends(db)):
        c = ContentItem(**body.model_dump())
        s.add(c)
        s.commit()
        return {"id": c.id}

    # ------------------------------------------------------------------ offline: dictionary, reader, practice
    @app.get("/api/dictionary")
    def dict_stats():
        return dictionary().stats()

    @app.get("/api/dictionary/search")
    def dict_search(q: str = Query(min_length=1, max_length=80)):
        return dictionary().search(q)

    @app.get("/api/dictionary/say")
    def dict_say(q: str = Query(min_length=1, max_length=80)):
        """Sentences that say this English: "I'm hungry" gives Mi tin hamber."""
        return dictionary().say(q)

    @app.get("/api/dictionary/browse")
    def dict_browse(letter: str = "", sort: str = "az", offset: int = 0, all: bool = False):
        return dictionary().browse(letter=letter[:2], only_translated=not all, offset=max(0, offset), limit=100, sort=sort)

    @app.get("/api/dictionary/word/{word:path}")  # "ke / por / mester / sa + verb" has slashes in it
    def dict_word(word: str):
        out = dictionary().lookup(word)
        if not out and word.lower() in pack.first_names | load_story(cfg.language_pack).names:
            return {"word": word, "name": True}  # Rudy, in one of the sentences
        if not out:
            raise HTTPException(404, "not in the dictionary")
        return out

    @app.post("/api/read")
    def read(body: ReadText, s=Depends(db)):
        lr = s.get(Learner, body.learner_id) if body.learner_id else None
        return {"tokens": library(s).own(lr, body.text) if lr else dictionary().read(body.text)}

    @app.get("/api/learners/{learner_id}/words")
    def saved_words(learner_id: int, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        d = dictionary()
        out = []
        for w in (lr.preferences or {}).get("saved_words", []):
            e = d.lookup(w["word"])
            out.append({**w, "brief": "; ".join((e or {}).get("en", [])[:3])})
        return out

    @app.get("/api/learners/{learner_id}/met")
    def met_words(learner_id: int, s=Depends(db)):
        """The words and phrases the learner has met in the course, the shakiest first."""
        lr = learner_or_404(s, learner_id)
        out = []
        for li in sorted(Profile(s, cfg).all(lr), key=lambda x: (x.mastery, x.item_id)):
            it = pack.items.get(li.item_id)
            if it and it.kind != "pattern":
                out += [{"word": w, "brief": g, "mastery": round(li.mastery, 2)} for w, g in (it.senses or {it.form: it.gloss}).items()]
        return out

    @app.post("/api/learners/{learner_id}/words")
    def save_word(learner_id: int, body: SavedWord, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        prefs = dict(lr.preferences or {})
        words = [w for w in prefs.get("saved_words", []) if w["word"].lower() != body.word.lower()]
        prefs["saved_words"] = [{"word": body.word, "note": body.note}] + words
        lr.preferences = prefs
        s.commit()
        return {"ok": True, "count": len(prefs["saved_words"])}

    @app.delete("/api/learners/{learner_id}/words/{word:path}")
    def unsave_word(learner_id: int, word: str, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        prefs = dict(lr.preferences or {})
        prefs["saved_words"] = [w for w in prefs.get("saved_words", []) if w["word"].lower() != word.lower()]
        lr.preferences = prefs
        s.commit()
        return {"ok": True}

    def practice(s, lr: Learner) -> OfflinePractice:
        """Practice follows the course: sentences as hard as where the learner is, and new words from that unit."""
        o, p = OfflinePractice(s, pack, dictionary(), cfg), course_path(s)
        o.level, o.coming = p.level(lr), p.coming(lr)
        return o

    def offline_episode(s, task_id: int) -> tuple[Learner, Episode]:
        ep = s.get(Episode, task_id)
        if not ep or ep.kind != "offline":
            raise HTTPException(404, "no such task")
        return s.get(Learner, ep.learner_id), ep

    @app.post("/api/learners/{learner_id}/practice")
    def practice_next(learner_id: int, kind: str | None = Query(default=None, pattern="^(spot|meaning|gap)$"), s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        out = practice(s, lr).next_task(lr, kind)
        s.commit()
        return out

    @app.post("/api/practice/{task_id}/answer")
    def practice_answer(task_id: int, body: OfflineAnswer, s=Depends(db)):
        lr, ep = offline_episode(s, task_id)
        out = practice(s, lr).answer(lr, ep, answer=body.answer, token=body.token, option=body.option)
        s.commit()
        return out

    @app.post("/api/practice/{task_id}/hint")
    def practice_hint(task_id: int, s=Depends(db)):
        lr, ep = offline_episode(s, task_id)
        out = practice(s, lr).hint(lr, ep)
        s.commit()
        return out

    @app.post("/api/practice/{task_id}/claim")
    def practice_claim(task_id: int, s=Depends(db)):
        lr, ep = offline_episode(s, task_id)
        out = practice(s, lr).claim(lr, ep)
        s.commit()
        return out

    # ------------------------------------------------------------------ the course path
    def course_path(s) -> CoursePath:
        return CoursePath(s, pack, dictionary(), load_course(cfg.language_pack), cfg, pack_name=cfg.language_pack)

    def run_or_404(s, run_id: int) -> tuple[Learner, LessonRun]:
        run = s.get(LessonRun, run_id)
        if not run:
            raise HTTPException(404, "no such lesson")
        return s.get(Learner, run.learner_id), run

    @app.get("/api/learners/{learner_id}/path")
    def path_status(learner_id: int, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        lr.preferences = {**(lr.preferences or {}), "opened_at": utcnow().isoformat()}  # who the Mac app goes on with
        s.commit()  # right away: a text that is being saved meanwhile writes to the same field
        out = course_path(s).status(lr)
        out["writing"] = desk(s).brief(lr)
        out["read"] = library(s).suggestion(lr)
        s.commit()
        return out

    @app.get("/api/learners/{learner_id}/week")
    def week(learner_id: int, back: int = 0, s=Depends(db)):
        """Seven days looked back on; `back` counts how many weeks ago they ended."""
        lr = learner_or_404(s, learner_id)
        return Week(course_path(s), load_readings(cfg.language_pack)).report(lr, min(max(back, 0), 520))

    @app.post("/api/learners/{learner_id}/lessons")
    def lesson_start(learner_id: int, body: StartLesson, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        p = course_path(s)
        beside = body.node in ("refresh", "again", "chain", "patterns", "sentences") or body.node.startswith(("jump:", "mend:"))
        if body.node.startswith("drill:"):
            beside = body.node[6:] in p.ex.grammar
        if body.node.startswith("say:"):
            beside = body.node[4:] in {f"{c['unit']}.story" for c in library(s).chapters(lr)}  # only a scene that has been read
        if not beside and body.node not in p.course.nodes:
            raise HTTPException(404, "no such lesson")
        if body.node.startswith(("jump:", "mend:")) and body.node[5:] not in p.course.units:
            raise HTTPException(404, "no such unit")
        if body.node.startswith("mend:") and not p.missed_in_check(lr, body.node[5:]):
            raise HTTPException(409, "there is nothing left from the last check to practise")
        if body.node == "sentences" and not p.sentence_items(lr):
            raise HTTPException(409, "you need a few more words for this. The lessons on the Learn page bring them.")
        run = p.start(lr, body.node, Week(p).again(lr) if body.node == "again" else None, fresh=body.fresh)
        out = p.exercise(lr, run)
        s.commit()
        return out

    @app.get("/api/lessons/{run_id}")
    def lesson_get(run_id: int, s=Depends(db)):
        lr, run = run_or_404(s, run_id)
        out = course_path(s).exercise(lr, run)
        s.commit()
        return out

    @app.post("/api/lessons/{run_id}/answer")
    def lesson_answer(run_id: int, body: LessonAnswer, s=Depends(db)):
        lr, run = run_or_404(s, run_id)
        out = course_path(s).answer(lr, run, answer=body.answer, token=body.token, option=body.option, order=body.order)
        s.commit()
        return out

    @app.post("/api/lessons/{run_id}/hint")
    def lesson_hint(run_id: int, s=Depends(db)):
        lr, run = run_or_404(s, run_id)
        out = course_path(s).hint(lr, run)
        s.commit()
        return out

    @app.post("/api/lessons/{run_id}/next")
    def lesson_next(run_id: int, s=Depends(db)):
        lr, run = run_or_404(s, run_id)
        out = course_path(s).advance(lr, run)
        s.commit()
        return out

    @app.post("/api/lessons/{run_id}/claim")
    def lesson_claim(run_id: int, s=Depends(db)):
        lr, run = run_or_404(s, run_id)
        out = course_path(s).claim(lr, run)
        s.commit()
        return out

    @app.get("/api/learners/{learner_id}/units/{unit_id}")
    def unit_guide(learner_id: int, unit_id: str, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        p = course_path(s)
        if unit_id not in p.course.units:
            raise HTTPException(404, "no such unit")
        return p.guide(lr, unit_id)

    # ------------------------------------------------------------------ the Grammar page
    @app.get("/api/learners/{learner_id}/grammar")
    def grammar_map(learner_id: int, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        return GrammarMap(course_path(s), cfg.language_pack).overview(lr)

    @app.get("/api/learners/{learner_id}/grammar/{pattern}")
    def grammar_card(learner_id: int, pattern: str, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        gm = GrammarMap(course_path(s), cfg.language_pack)
        if pattern not in gm.ex.grammar:
            raise HTTPException(404, "no such pattern")
        return gm.card(lr, pattern)

    # ------------------------------------------------------------------ the writing page
    def desk(s) -> Desk:
        return Desk(course_path(s), cfg.language_pack)

    def text_or_404(s, text_id: int) -> tuple[Learner, LearnerText]:
        t = s.get(LearnerText, text_id)
        if not t:
            raise HTTPException(404, "no such text")
        return s.get(Learner, t.learner_id), t

    @app.get("/api/learners/{learner_id}/texts")
    def writing_home(learner_id: int, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        return {**desk(s).home(lr), "drafts": (lr.preferences or {}).get("drafts", {})}

    @app.put("/api/learners/{learner_id}/texts/drafts")
    def keep_drafts(learner_id: int, body: Drafts, s=Depends(db)):
        """What is being written and not saved yet, by question or text (see drafts in write.js)."""
        lr = learner_or_404(s, learner_id)
        lr.preferences = {**(lr.preferences or {}), "drafts": body.root}
        s.commit()
        return {"ok": True}

    @app.post("/api/learners/{learner_id}/texts/read")
    def read_over(learner_id: int, body: DeskText, s=Depends(db)):
        """What to look at again in a text. Offline; nothing is kept."""
        return desk(s).read(learner_or_404(s, learner_id), body.text, done=body.done, prompt=body.prompt)

    @app.post("/api/learners/{learner_id}/texts")
    def keep_text(learner_id: int, body: DeskText, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        if not body.text.strip():
            raise HTTPException(422, "there is nothing to keep yet")
        t = None
        if body.id is not None:
            owner, t = text_or_404(s, body.id)
            if owner.id != lr.id:
                raise HTTPException(404, "no such text")
        out = desk(s).keep(lr, body.text, body.prompt, t)
        s.commit()
        return out

    @app.post("/api/learners/{learner_id}/own-words")
    def own_word(learner_id: int, body: SavedWord, s=Depends(db)):
        """A name, or a word the learner knows is right: the check leaves it alone from now on."""
        desk(s).own_word(learner_or_404(s, learner_id), body.word)
        s.commit()
        return {"ok": True}

    @app.get("/api/texts/{text_id}")
    def get_text(text_id: int, s=Depends(db)):
        lr, t = text_or_404(s, text_id)
        dk = desk(s)
        return {**dk.text_json(t), "turns": dk.turns(lr, t)}

    @app.delete("/api/texts/{text_id}")
    def delete_text(text_id: int, s=Depends(db)):
        _, t = text_or_404(s, text_id)
        s.delete(t)
        s.commit()
        return {"ok": True}

    @app.post("/api/texts/{text_id}/turns")
    def turn_around(text_id: int, body: TurnAnswer, s=Depends(db)):
        lr, t = text_or_404(s, text_id)
        out = desk(s).turn(lr, t, body.n, body.answer)
        if out is None:
            raise HTTPException(404, "no such change")
        s.commit()
        return out

    def lab() -> Lab:
        return Lab(Proof(pack, dictionary()), cfg.language_pack)

    @app.get("/api/lab")
    def lab_options():
        return lab().options()

    @app.post("/api/lab")
    def lab_say(body: LabChoice):
        """The sentence for these choices, or why two of them don't go together."""
        return lab().show(body.now, body.before)

    # ------------------------------------------------------------------ the library
    def library(s) -> Library:
        return Library(course_path(s), cfg.language_pack)

    def reading_or_404(lib: Library, reading_id: str):
        r = lib.reading(reading_id)
        if not r:
            raise HTTPException(404, "no such text")
        return r

    @app.get("/api/learners/{learner_id}/readings")
    def readings(learner_id: int, s=Depends(db)):
        """The texts of the library, the easiest for this learner first, and the chapters of the story so far."""
        return library(s).shelf(learner_or_404(s, learner_id))

    @app.get("/api/learners/{learner_id}/readings/{reading_id}")
    def reading(learner_id: int, reading_id: str, s=Depends(db)):
        lr, lib = learner_or_404(s, learner_id), library(s)
        return lib.open(lr, reading_or_404(lib, reading_id))

    @app.post("/api/learners/{learner_id}/readings/{reading_id}/check")
    def reading_check(learner_id: int, reading_id: str, body: Pick, s=Depends(db)):
        learner_or_404(s, learner_id)
        lib = library(s)
        r = reading_or_404(lib, reading_id)
        if body.n >= len(r.questions):
            raise HTTPException(404, "no such question")
        return lib.check(r, body.n, body.option)

    @app.post("/api/learners/{learner_id}/readings/{reading_id}/finish")
    def reading_finish(learner_id: int, reading_id: str, body: Picks, s=Depends(db)):
        lr, lib = learner_or_404(s, learner_id), library(s)
        r = reading_or_404(lib, reading_id)
        if len(body.picks) != len(r.questions):
            raise HTTPException(422, "answer every question first")
        out = lib.finish(lr, r, body.picks, body.seconds)
        s.commit()
        return out

    @app.get("/api/learners/{learner_id}/chapters/{unit}")
    def chapter(learner_id: int, unit: str, s=Depends(db)):
        out = library(s).chapter(learner_or_404(s, learner_id), unit)
        if not out:
            raise HTTPException(404, "not played yet")
        return out

    @app.get("/api/content/{content_id}")
    def get_content(content_id: int, s=Depends(db)):
        c = s.get(ContentItem, content_id)
        if not c:
            raise HTTPException(404, "no such material")
        return {"id": c.id, "title": c.title, "kind": c.kind, "url": c.url, "text": c.text, "tags": c.tags}

    if WEB.exists():
        app.mount("/static", StaticFiles(directory=WEB), name="static")

        @app.get("/")
        def index():
            return FileResponse(WEB / "index.html")

        @app.get("/sw.js")
        def sw():
            return FileResponse(WEB / "sw.js", media_type="application/javascript")

    return app


app = create_app()
