"""Putting right what an older version wrote down wrongly. Runs when the app opens its database, once for each learner.

The tutor's level test used to write down every word below the level it found as known. Seven questions became 350
"learned" words, and the Learn page ticked off lessons in units that nobody had opened. The test has stopped doing
that (engine/placement.py); here the rows it left behind go. What the learner really answered stays, without the
head start the guess gave it. A copy of the database is made before anything is taken out.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .db import Episode, Learner, LearnerItem, utcnow
from .engine.course import load_course

log = logging.getLogger(__name__)

DONE = "guesses_dropped"  # in the learner's preferences, once they have been through this
GUESS = 0.6  # the mastery a guess was written down with
KEEPS = 0.55  # how much of the old mastery is left after each answer (profile.py)


def back_up(s: Session) -> Path | None:
    """A copy next to the database, once a day at most. None for a database that isn't a file."""
    url = s.get_bind().url
    if not url.drivername.startswith("sqlite") or not url.database or url.database == ":memory:":
        return None
    src = Path(url.database)
    dst = src.with_name(f"{src.stem}-backup-{utcnow().date().isoformat()}.db")
    if not dst.exists():
        part = dst.with_suffix(".part")
        a, b = sqlite3.connect(src), sqlite3.connect(part)
        try:
            a.backup(b)
        finally:
            a.close()
            b.close()
        part.replace(dst)
    return dst


def _drop_guesses(s: Session, lr: Learner, rows: list[LearnerItem], skipped: set[str]) -> int:
    answered = {e.item_id: e for e in s.scalars(select(Episode).where(Episode.learner_id == lr.id, Episode.kind == "probe").order_by(Episode.id))
                if (e.outcome or {}).get("success")}
    gone = 0
    for li in rows:
        if li.item_id in skipped:  # skipped by a test on the Learn page: known until an answer says otherwise
            continue
        n = len(li.hint_history or [])
        if n:
            li.mastery = round(max(0.0, li.mastery - GUESS * KEEPS**n), 4)
            li.mastered = bool(li.mastered and li.mastery >= 0.7)
        elif li.item_id in answered:  # one of the test's own questions, and it was answered right
            e = answered[li.item_id]
            day = e.finished_at or e.started_at or utcnow()
            li.mastery, li.hint_history, li.contexts, li.days_correct, li.spacing_stage = 0.45, [0], ["placement"], [day.date().isoformat()], 1
            li.next_due = li.next_due or day + timedelta(days=1)
        else:
            s.delete(li)
            gone += 1
            continue
        li.assumed_from_placement = False
    return gone


def run(SessionLocal: sessionmaker, pack_name: str) -> int:
    """How many guesses were taken out. Whatever goes wrong here, the app still opens, and it is tried again next time."""
    gone = 0
    try:
        with SessionLocal() as s:
            for lr in s.scalars(select(Learner)).all():
                prefs = dict(lr.preferences or {})
                if prefs.get(DONE):
                    continue
                rows = list(s.scalars(select(LearnerItem).where(LearnerItem.learner_id == lr.id, LearnerItem.assumed_from_placement.is_(True))))
                if rows:
                    back_up(s)
                    units = load_course(pack_name).units if prefs.get("tested_out") else {}
                    gone += _drop_guesses(s, lr, rows, {i for u in prefs.get("tested_out", []) if u in units for i in units[u].items})
                lr.preferences = {**prefs, DONE: True}
            s.commit()
    except Exception:
        log.exception("could not tidy up after the old level test")
        return 0
    if gone:
        log.info("took out %d words the old level test had only guessed", gone)
    return gone
