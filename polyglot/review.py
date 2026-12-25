"""Weekly review: Claude reads each learner's week and writes short teaching notes
(what works, what doesn't, recurring mistakes, 1-3 ideas to test). The notes go into every
session's system prompt; the learner can read and edit them in the app.

In the app: Progress, "Write new notes". From a Terminal install, e.g. weekly with cron:
    python -m polyglot.review          (Batch API, half price)
    python -m polyglot.review --now    (direct call, immediate)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import timedelta

from sqlalchemy import select

from .adapters.llm import MAX_TOKENS, LLM, LLMError, make_llm, response_cost
from .config import settings
from .db import Episode, Learner, StudySession, Turn, make_session_factory, utcnow
from .engine.prompts import NOTES_SCHEMA
from .engine.strategy import StrategyLearner
from .langpack import load_pack
from .spend import Metered, Purse
from .trouble import explain

REVIEW_EFFORT = "high"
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
    if all(s.mode == "offline" for s in sessions):
        return None  # nothing the tutor could learn from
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


def save_notes(learner: Learner, data: dict) -> str:
    learner.teaching_notes = f"(Weekly review {utcnow():%Y-%m-%d})\n{format_notes(data)}"
    return learner.teaching_notes


def write_notes(db, llm: LLM, learner: Learner) -> str | None:
    """Review one learner's week right now. None when there was no tutor session to review."""
    text = build_review_input(db, learner)
    if not text:
        return None
    return save_notes(learner, llm.generate_json(system=REVIEW_SYSTEM, messages=[{"role": "user", "content": text}], schema=NOTES_SCHEMA).data)


def _batch(client, inputs: dict[int, str]) -> tuple[dict[int, dict], list[tuple[str, float]]]:
    """All learners at once through the Batch API, at half the price: (notes per learner, what each call cost)."""
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    batch = client.messages.batches.create(
        requests=[
            Request(
                custom_id=f"learner-{lid}",
                params=MessageCreateParamsNonStreaming(
                    model=settings.review_model,
                    max_tokens=MAX_TOKENS,
                    system=REVIEW_SYSTEM,
                    output_config={"effort": REVIEW_EFFORT, "format": {"type": "json_schema", "schema": NOTES_SCHEMA}},
                    messages=[{"role": "user", "content": text}],
                ),
            )
            for lid, text in inputs.items()
        ]
    )
    print(f"Submitted batch {batch.id}; waiting (usually under an hour)...")
    while client.messages.batches.retrieve(batch.id).processing_status != "ended":
        time.sleep(60)
    results, calls = {}, []
    for r in client.messages.batches.results(batch.id):
        lid = int(r.custom_id.split("-", 1)[1])
        if r.result.type != "succeeded":
            print(f"learner {lid}: {r.result.type}", file=sys.stderr)
            continue
        msg = r.result.message
        calls.append((msg.model, response_cost(msg) / 2))
        if msg.stop_reason == "end_turn":
            results[lid] = json.loads(next(b.text for b in reversed(msg.content) if b.type == "text"))
        else:
            print(f"learner {lid}: no usable output ({msg.stop_reason})", file=sys.stderr)
    return results, calls


def run(now: bool = False) -> int:
    load_pack(settings.language_pack)  # fail early if the pack is broken
    Session = make_session_factory(settings.database_url)
    with Session() as db:
        learners = {lr.id: lr for lr in db.scalars(select(Learner))}
        inputs = {lid: text for lid, lr in learners.items() if (text := build_review_input(db, lr))}
        if not inputs:
            print("No sessions this week; nothing to review.")
            return 0
        failed = 0
        if now or not settings.review_use_batch:
            meter = Metered(make_llm(settings.llm_provider, settings.review_model, REVIEW_EFFORT))
            for lid in inputs:
                try:
                    write_notes(db, meter, learners[lid])
                    print(f"Updated notes for {learners[lid].name}")
                except LLMError as e:
                    failed += 1
                    print(f"{learners[lid].name}: {explain(e.kind, e.detail, model=settings.review_model, spent=0, limit=0)['title']}", file=sys.stderr)
            calls = meter.calls
        else:
            import anthropic

            results, calls = _batch(anthropic.Anthropic(), inputs)
            for lid, data in results.items():
                save_notes(learners[lid], data)
                print(f"Updated notes for {learners[lid].name}")
        Purse(db, settings).add(calls, "notes")
        db.commit()
    return 1 if failed else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--now", action="store_true", help="call directly instead of the Batch API")
    sys.exit(run(now=ap.parse_args().now))
