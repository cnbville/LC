"""Learner data. Relational because profiles, item history and schedules must last."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    inspect,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Learner(Base):
    __tablename__ = "learners"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    support_language: Mapped[str] = mapped_column(String(8), default="en")
    interests: Mapped[list] = mapped_column(JSON, default=list)
    # Skills scored separately, 0..1.
    skills: Mapped[dict] = mapped_column(
        JSON, default=lambda: {"reading": 0.0, "writing": 0.0}
    )
    level: Mapped[float] = mapped_column(Float, default=0.0)  # 0 = not placed yet
    placed: Mapped[bool] = mapped_column(Boolean, default=False)
    placement_state: Mapped[dict] = mapped_column(JSON, default=dict)
    recent_results: Mapped[list] = mapped_column(JSON, default=list)  # last 20 success flags
    teaching_notes: Mapped[str] = mapped_column(Text, default="")
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)  # learner wishes that override experiments
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    items: Mapped[list["LearnerItem"]] = relationship(back_populates="learner")


class LearnerItem(Base):
    """What one learner knows about one item."""

    __tablename__ = "learner_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"))
    item_id: Mapped[str] = mapped_column(String(64))
    mastery: Mapped[float] = mapped_column(Float, default=0.0)
    contexts: Mapped[list] = mapped_column(JSON, default=list)  # distinct context kinds seen correct
    days_correct: Mapped[list] = mapped_column(JSON, default=list)  # ISO dates with a correct use
    spacing_stage: Mapped[int] = mapped_column(Integer, default=0)
    next_due: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    hint_history: Mapped[list] = mapped_column(JSON, default=list)  # rungs needed, recent first
    error_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    assumed_from_placement: Mapped[bool] = mapped_column(Boolean, default=False)
    mastered: Mapped[bool] = mapped_column(Boolean, default=False)

    learner: Mapped[Learner] = relationship(back_populates="items")


class StudySession(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    mode: Mapped[str] = mapped_column(String(16), default="lesson")  # placement | lesson
    rating_difficulty: Mapped[str | None] = mapped_column(String(16), nullable=True)
    rating_fun: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    dial_settings: Mapped[dict] = mapped_column(JSON, default=dict)  # session-level dials
    planned_items: Mapped[list] = mapped_column(JSON, default=list)
    transcript: Mapped[list] = mapped_column(JSON, default=list)  # API messages for this session
    system_prompt: Mapped[str] = mapped_column(Text, default="")  # frozen per session so it caches
    last_break_offer: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)


class Episode(Base):
    """One target item going through the six-step loop (or a delayed check)."""

    __tablename__ = "episodes"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"))
    item_id: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), default="new")  # new | check | probe
    step: Mapped[str] = mapped_column(String(16), default="scene")
    hint_rung: Mapped[int] = mapped_column(Integer, default=0)
    max_rung: Mapped[int] = mapped_column(Integer, default=0)
    scene: Mapped[dict] = mapped_column(JSON, default=dict)
    dial_settings: Mapped[dict] = mapped_column(JSON, default=dict)  # how this item was taught
    outcome: Mapped[dict] = mapped_column(JSON, default=dict)
    origin_episode_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # for checks
    reward: Mapped[float | None] = mapped_column(Float, nullable=True)
    finished: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Turn(Base):
    __tablename__ = "turns"
    id: Mapped[int] = mapped_column(primary_key=True)
    episode_id: Mapped[int | None] = mapped_column(ForeignKey("episodes.id"), nullable=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    role: Mapped[str] = mapped_column(String(16))  # learner | tutor
    text: Mapped[str] = mapped_column(Text)
    step: Mapped[str] = mapped_column(String(16), default="")
    assessment: Mapped[dict] = mapped_column(JSON, default=dict)
    spelling_flags: Mapped[list] = mapped_column(JSON, default=list)
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DialArm(Base):
    """Beta posterior for one setting of one dial, per learner (Thompson sampling)."""

    __tablename__ = "dial_arms"
    id: Mapped[int] = mapped_column(primary_key=True)
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"))
    dial: Mapped[str] = mapped_column(String(32))
    arm: Mapped[str] = mapped_column(String(32))
    alpha: Mapped[float] = mapped_column(Float, default=1.0)
    beta: Mapped[float] = mapped_column(Float, default=1.0)
    pulls: Mapped[int] = mapped_column(Integer, default=0)


class ContentItem(Base):
    """Authentic material the learner adds: song lyrics, clip transcripts, stories, with a link."""

    __tablename__ = "content"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(16))  # song | clip | story | news
    url: Mapped[str] = mapped_column(String(500), default="")
    text: Mapped[str] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LessonRun(Base):
    """One go at a node of the course path: a lesson, a unit review, a unit check or a jump-ahead test."""

    __tablename__ = "lesson_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"))
    session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id"), nullable=True)
    node_id: Mapped[str] = mapped_column(String(40))  # "s1u2.l3", "s1u2.story", "s1u2.review", "s1u2.check", "jump:s2u1", "read:mars"
    kind: Mapped[str] = mapped_column(String(16))  # lesson | grammar | story | review | check | jump | read
    queue: Mapped[list] = mapped_column(JSON, default=list)  # [{"item": id, "mode": intro|use|review|check|retry}]
    pos: Mapped[int] = mapped_column(Integer, default=0)
    episode_ids: Mapped[list] = mapped_column(JSON, default=list)  # one per queue entry, as they are built
    results: Mapped[list] = mapped_column(JSON, default=list)  # [{"item", "type", "success", "rungs"}]
    xp: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    day: Mapped[str] = mapped_column(String(10), default="")  # local date it was finished on, for the streak
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class LearnerText(Base):
    """Something the learner wrote on the writing page and kept."""

    __tablename__ = "texts"
    id: Mapped[int] = mapped_column(primary_key=True)
    learner_id: Mapped[int] = mapped_column(ForeignKey("learners.id"))
    prompt: Mapped[str] = mapped_column(String(40), default="")  # the question it answers; "" for a text of their own
    text: Mapped[str] = mapped_column(Text)
    sentences: Mapped[int] = mapped_column(Integer, default=0)
    words: Mapped[int] = mapped_column(Integer, default=0)
    patterns: Mapped[list] = mapped_column(JSON, default=list)  # the course's patterns in its clean sentences
    credited: Mapped[list] = mapped_column(JSON, default=list)  # items this text has already counted for
    turned: Mapped[dict] = mapped_column(JSON, default=dict)  # "Turn it around": how each change went
    xp: Mapped[int] = mapped_column(Integer, default=0)
    day: Mapped[str] = mapped_column(String(10), default="")  # local date it was written on, for the streak
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Spend(Base):
    """One call to the model and what it cost, also when it failed. The monthly limit adds these up."""

    __tablename__ = "spend"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    what: Mapped[str] = mapped_column(String(16), default="tutor")  # tutor | notes
    model: Mapped[str] = mapped_column(String(64), default="")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)


class AppSetting(Base):
    """Settings changed inside the app, for everyone who learns on this computer."""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


def _add_missing_columns(engine) -> None:
    """Tiny forward-only migration: a database made by an older version gets new columns added
    (as NULL for existing rows), so learner data carries over between versions."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    ctype = col.type.compile(engine.dialect)
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {ctype}'))


def make_session_factory(url: str):
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    engine = create_engine(url, **kwargs)
    Base.metadata.create_all(engine)
    _add_missing_columns(engine)
    return sessionmaker(engine, expire_on_commit=False)
