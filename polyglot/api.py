"""HTTP API and static web app. Run:  uvicorn polyglot.api:app --reload"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from .adapters.llm import LLM, LLMError, make_llm
from .config import Settings, settings as default_settings
from .db import ContentItem, Episode, Learner, StudySession, Turn, make_session_factory
from .engine.loop import HINT_TOKEN, Tutor, TutorReply
from .engine.profile import Profile
from .engine.strategy import StrategyLearner
from .langpack import load_pack

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent / "web"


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


class Say(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class EndSession(BaseModel):
    difficulty: str | None = Field(default=None, pattern="^(too_easy|about_right|too_hard)$")
    fun: bool | None = None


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
        "spelling_flags": r.spelling_flags,
        "kind": r.kind,
        "hint_rung": r.hint_rung,
        "finished_item": r.finished_item,
    }


def create_app(cfg: Settings | None = None, llm: LLM | None = None) -> FastAPI:
    cfg = cfg or default_settings
    pack = load_pack(cfg.language_pack)
    SessionLocal = make_session_factory(cfg.database_url)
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

    def tutor(s) -> Tutor:
        return Tutor(s, get_llm(), pack, cfg)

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

    def model_call(fn):
        try:
            return fn()
        except LLMError as e:
            log.exception("model call failed")
            raise HTTPException(502, f"The tutor model could not answer: {e}") from e

    @app.get("/api/health")
    def health():
        return {"ok": True, "provider": cfg.llm_provider, "live_model": cfg.live_model, "language": pack.name}

    @app.get("/api/learners")
    def list_learners(s=Depends(db)):
        return [{"id": lr.id, "name": lr.name, "placed": lr.placed, "level": lr.level} for lr in s.scalars(select(Learner))]

    @app.post("/api/learners")
    def create_learner(body: NewLearner, s=Depends(db)):
        if body.support_language not in pack.support_languages:
            raise HTTPException(400, f"support_language must be one of {list(pack.support_languages)}")
        if s.scalars(select(Learner).where(Learner.name == body.name)).first():
            raise HTTPException(409, "name taken")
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
                    "mastery": round(li.mastery, 2),
                    "mastered": li.mastered,
                    "contexts": li.contexts,
                    "next_due": li.next_due.isoformat() if li.next_due else None,
                    "hints_recent": li.hint_history[:3],
                    "from_placement": li.assumed_from_placement,
                }
            )
        sessions = s.scalars(select(StudySession).where(StudySession.learner_id == lr.id)).all()
        out = {
            "name": lr.name,
            "level": lr.level,
            "placed": lr.placed,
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
            "due_count": len(p.due(lr)),
            "mastered_count": sum(1 for i in items if i["mastered"]),
            "in_progress_count": sum(1 for i in items if not i["mastered"] and i["mastery"] > 0),
            "minutes_total": round(sum(((x.ended_at or x.started_at) - x.started_at).total_seconds() for x in sessions) / 60),
            "model_cost_usd": round(sum(x.cost_usd or 0 for x in sessions), 4),
        }
        s.commit()
        return out

    @app.post("/api/learners/{learner_id}/sessions")
    def start(learner_id: int, s=Depends(db)):
        lr = learner_or_404(s, learner_id)
        return reply_json(model_call(lambda: tutor(s).start_session(lr)))

    @app.get("/api/learners/{learner_id}/open-session")
    def open_session(learner_id: int, s=Depends(db)):
        """The learner's unfinished session, with its conversation, so the app can pick up after a reload."""
        ss = s.scalars(
            select(StudySession)
            .where(StudySession.learner_id == learner_id, StudySession.ended_at.is_(None))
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
                "turns": [{"role": t.role, "text": t.text} for t in turns],
            }
        }

    @app.post("/api/sessions/{session_id}/messages")
    def say(session_id: int, body: Say, s=Depends(db)):
        ss = session_or_404(s, session_id)
        if ss.ended_at:
            raise HTTPException(409, "session ended")
        lr = s.get(Learner, ss.learner_id)
        return reply_json(model_call(lambda: tutor(s).respond(lr, ss, body.text)))

    @app.post("/api/sessions/{session_id}/hint")
    def hint(session_id: int, s=Depends(db)):
        ss = session_or_404(s, session_id)
        lr = s.get(Learner, ss.learner_id)
        return reply_json(model_call(lambda: tutor(s).respond(lr, ss, HINT_TOKEN)))

    @app.post("/api/sessions/{session_id}/continue")
    def cont(session_id: int, s=Depends(db)):
        ss = session_or_404(s, session_id)
        lr = s.get(Learner, ss.learner_id)
        return reply_json(model_call(lambda: tutor(s).continue_after_break(lr, ss)))

    @app.post("/api/sessions/{session_id}/end")
    def end(session_id: int, body: EndSession, s=Depends(db)):
        ss = session_or_404(s, session_id)
        tutor(s).end_session(ss, body.difficulty, body.fun)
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
