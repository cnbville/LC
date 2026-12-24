"""Weekly review: Claude reads each learner's week and writes short teaching notes
(what works, what doesn't, recurring mistakes, 1-3 ideas to test). The notes go into every
session's system prompt; Cain can read and edit them in the app.

Run weekly, e.g. from cron:  python -m polyglot.review          (Batch API, half price)
                             python -m polyglot.review --now    (direct call, immediate)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import timedelta

from sqlalchemy import select

from .config import settings
from .db import Episode, Learner, StudySession, Turn, make_session_factory, utcnow
from .engine.prompts import NOTES_SCHEMA
from .engine.strategy import StrategyLearner
from .langpack import load_pack

REVIEW_SYSTEM = """You review one learner's week with an AI language tutor for Papiamentu (Curaçao).
Write short, concrete teaching notes another tutor can follow next week: what works for this
learner, what doesn't, recurring mistakes, and at most three ideas to test. Notice things the
numbers miss (e.g. "guesses from Spanish and overdoes it", "lights up with music").
Also list any tutor lines that may not be natural Curaçao Papiamentu (Aruban spelling, odd phrasing)."""


def build_review_input(db, learner: Learner, days: int = 7) -> str | None:
    since = utcnow() - timedelta(days=days)
    sessions = db.scalars(
        select(StudySession).where(StudySession.learner_id == learner.id, StudySession.started_at >= since)
    ).all()
    if not sessions:
        return None
    lines = [f"Learner: {learner.name}. Level {learner.level:.1f}. Current notes:\n{learner.teaching_notes or '(none)'}\n"]
    for s in sessions:
        lines.append(f"\n## Session {s.id} ({s.started_at:%a %d %b}) rating={s.rating_difficulty} fun={s.rating_fun} dials={s.dial_settings}")
        for ep in db.scalars(select(Episode).where(Episode.session_id == s.id)):
            lines.append(f"- {ep.kind} {ep.item_id} dials={ep.dial_settings} outcome={ep.outcome} reward={ep.reward}")
        for t in db.scalars(select(Turn).where(Turn.session_id == s.id).order_by(Turn.id)):
            who = "LEARNER" if t.role == "learner" else "TUTOR"
            lines.append(f"  {who} [{t.step}]: {t.text[:400]}")
    strat = StrategyLearner(db, settings).summary(learner)
    lines.append(f"\nStrategy learner estimates (mean reward per setting): {json.dumps(strat)}")
    return "\n".join(lines)[:400_000]


def format_notes(data: dict) -> str:
    out = []
    for key, title in [
        ("what_works", "What works"),
        ("what_does_not", "What doesn't"),
        ("recurring_mistakes", "Recurring mistakes"),
        ("ideas_to_test", "Ideas to test next week"),
        ("papiamentu_concerns", "Papiamentu to double-check"),
    ]:
        if data.get(key):
            out.append(f"{title}:\n" + "\n".join(f"- {x}" for x in data[key]))
    return "\n\n".join(out)


def _params(text: str) -> dict:
    return {
        "model": settings.review_model,
        "max_tokens": 8000,
        "system": REVIEW_SYSTEM,
        "output_config": {"effort": "high", "format": {"type": "json_schema", "schema": NOTES_SCHEMA}},
        "messages": [{"role": "user", "content": text}],
    }


def run(now: bool = False) -> int:
    import anthropic

    load_pack(settings.language_pack)  # fail early if the pack is broken
    Session = make_session_factory(settings.database_url)
    client = anthropic.Anthropic()
    with Session() as db:
        inputs = {}
        for learner in db.scalars(select(Learner)):
            text = build_review_input(db, learner)
            if text:
                inputs[learner.id] = text
        if not inputs:
            print("No sessions this week; nothing to review.")
            return 0
        results: dict[int, dict] = {}
        if now or not settings.review_use_batch:
            for lid, text in inputs.items():
                resp = client.messages.create(**_params(text))
                if resp.stop_reason == "end_turn":
                    results[lid] = json.loads(next(b.text for b in reversed(resp.content) if b.type == "text"))
                else:
                    print(f"learner {lid}: no usable output ({resp.stop_reason})", file=sys.stderr)
        else:
            from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
            from anthropic.types.messages.batch_create_params import Request

            batch = client.messages.batches.create(
                requests=[
                    Request(custom_id=f"learner-{lid}", params=MessageCreateParamsNonStreaming(**_params(t)))
                    for lid, t in inputs.items()
                ]
            )
            print(f"Submitted batch {batch.id}; waiting (usually under an hour)...")
            while client.messages.batches.retrieve(batch.id).processing_status != "ended":
                time.sleep(60)
            for r in client.messages.batches.results(batch.id):
                lid = int(r.custom_id.split("-", 1)[1])
                if r.result.type == "succeeded" and r.result.message.stop_reason == "end_turn":
                    msg = r.result.message
                    results[lid] = json.loads(next(b.text for b in reversed(msg.content) if b.type == "text"))
                else:
                    print(f"learner {lid}: {r.result.type}", file=sys.stderr)
        for lid, data in results.items():
            learner = db.get(Learner, lid)
            stamp = utcnow().strftime("%Y-%m-%d")
            learner.teaching_notes = f"(Weekly review {stamp})\n{format_notes(data)}"
            print(f"Updated notes for {learner.name}")
        db.commit()
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--now", action="store_true", help="call directly instead of the Batch API")
    sys.exit(run(now=ap.parse_args().now))
