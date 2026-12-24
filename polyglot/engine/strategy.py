"""Strategy learner: finds, per learner, which ways of teaching make things stick.

Each teaching choice is a dial with a few settings (arms). Each arm keeps a Beta posterior
of how well it works for this learner. Most decisions use the best-looking arm; about one
in five samples another (Thompson sampling), and only one or two dials are tested at a time
so a result can be traced to its cause. Rewards arrive days later, at the delayed check.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import DialArm, Episode, Learner, StudySession, utcnow


@dataclass(frozen=True)
class Dial:
    name: str
    arms: tuple[str, ...]
    default: str
    scope: str  # "episode" (chosen per item) or "session" (chosen once per session)
    description: str


DIALS: dict[str, Dial] = {
    d.name: d
    for d in [
        Dial(
            "presentation",
            ("song", "clip", "character_chat", "story", "picture_scene"),
            "character_chat",
            "episode",
            "How a new item first appears",
        ),
        Dial("support", ("rich", "medium", "none"), "medium", "episode", "How much support around it"),
        Dial(
            "first_nudge",
            ("question_back", "point_to_clue", "compare_known", "quick_gloss"),
            "question_back",
            "episode",
            "First nudge when stuck",
        ),
        Dial(
            "error_handling",
            ("character_misunderstands", "prompt_self_correct", "recast", "short_explanation"),
            "character_misunderstands",
            "episode",
            "How errors are handled",
        ),
        Dial("items_per_session", ("5", "10", "15"), "10", "session", "New items per session"),
        Dial("spacing", ("short", "long"), "long", "session", "When items come back"),
        Dial("support_language", ("a_lot", "a_little", "none"), "a_little", "session", "Support language"),
    ]
}

SPACING_DAYS = {"short": [1, 2, 4, 8, 16, 32], "long": [1, 3, 7, 16, 35, 75]}


class StrategyLearner:
    def __init__(self, db: Session, settings: Settings, rng: random.Random | None = None):
        self.db = db
        self.s = settings
        self.rng = rng or random.Random()

    # ---- arms -------------------------------------------------------------------------
    def _arms(self, learner: Learner, dial: Dial) -> dict[str, DialArm]:
        rows = self.db.scalars(
            select(DialArm).where(DialArm.learner_id == learner.id, DialArm.dial == dial.name)
        ).all()
        by_arm = {r.arm: r for r in rows}
        for arm in dial.arms:
            if arm not in by_arm:
                # Research default starts with a small head start so it is used until evidence says otherwise.
                prior = (2.0, 1.0) if arm == dial.default else (1.0, 1.0)
                row = DialArm(learner_id=learner.id, dial=dial.name, arm=arm, alpha=prior[0], beta=prior[1])
                self.db.add(row)
                by_arm[arm] = row
        self.db.flush()
        return by_arm

    def experimenting(self, learner: Learner) -> bool:
        first = self.db.scalars(
            select(StudySession.started_at)
            .where(StudySession.learner_id == learner.id)
            .order_by(StudySession.started_at)
            .limit(1)
        ).first()
        if first is None:
            return False
        return utcnow() - first >= timedelta(days=self.s.strategy_start_after_days)

    def active_dials(self, learner: Learner) -> list[str]:
        """The 1-2 dials under test right now: the ones we are least sure about."""
        if not self.experimenting(learner):
            return []

        def uncertainty(d: Dial) -> float:
            arms = self._arms(learner, d).values()
            return sum(1.0 / (a.alpha + a.beta) for a in arms) / len(d.arms)

        ranked = sorted(DIALS.values(), key=uncertainty, reverse=True)
        return [d.name for d in ranked[: self.s.dials_tested_at_once]]

    def choose(self, learner: Learner, scope: str, overrides: dict | None = None) -> dict:
        """Pick a setting for every dial of this scope. Learner requests override experiments."""
        overrides = overrides or {}
        active = set(self.active_dials(learner))
        out: dict[str, str] = {}
        for dial in DIALS.values():
            if dial.scope != scope:
                continue
            if dial.name in overrides and overrides[dial.name] in dial.arms:
                out[dial.name] = overrides[dial.name]
                continue
            arms = self._arms(learner, dial)
            best = max(arms.values(), key=lambda a: (a.alpha / (a.alpha + a.beta), a.arm == dial.default))
            choice = best.arm
            if dial.name in active and self.rng.random() < self.s.explore_rate:
                samples = {a.arm: self.rng.betavariate(a.alpha, a.beta) for a in arms.values()}
                choice = max(samples, key=samples.get)
            arms[choice].pulls += 1
            out[dial.name] = choice
        return out

    # ---- rewards ----------------------------------------------------------------------
    def reward(self, retention: float, engagement: float, rating: float | None) -> float:
        if rating is None:  # no rating given: spread its weight over the other two
            total = self.s.reward_retention + self.s.reward_engagement
            return (self.s.reward_retention * retention + self.s.reward_engagement * engagement) / total
        return (
            self.s.reward_retention * retention
            + self.s.reward_engagement * engagement
            + self.s.reward_rating * rating
        )

    def update(self, learner: Learner, dial_settings: dict, reward: float) -> None:
        reward = max(0.0, min(1.0, reward))
        for name, arm in dial_settings.items():
            dial = DIALS.get(name)
            if not dial or arm not in dial.arms:
                continue
            row = self._arms(learner, dial)[arm]
            row.alpha += reward
            row.beta += 1.0 - reward

    def credit_check(self, learner: Learner, check: Episode, origin: Episode | None) -> float | None:
        """Called when a delayed check finishes: score how the original teaching worked."""
        if origin is None:
            return None
        retention = float(check.outcome.get("credit", 0.0))
        sess = self.db.get(StudySession, origin.session_id)
        engagement = 0.0 if origin.outcome.get("abandoned") else 1.0
        rating = None
        if sess and sess.rating_difficulty:
            rating = {"about_right": 1.0, "too_easy": 0.4, "too_hard": 0.3}.get(sess.rating_difficulty, 0.5)
            if sess.rating_fun is not None:
                rating = 0.5 * rating + 0.5 * (1.0 if sess.rating_fun else 0.0)
        r = self.reward(retention, engagement, rating)
        settings = dict(origin.dial_settings)
        if sess:
            settings.update(sess.dial_settings)
        self.update(learner, settings, r)
        origin.reward = r
        return r

    def summary(self, learner: Learner) -> dict:
        out = {}
        for dial in DIALS.values():
            arms = self._arms(learner, dial)
            out[dial.name] = {
                a.arm: {"mean": round(a.alpha / (a.alpha + a.beta), 3), "pulls": a.pulls}
                for a in arms.values()
            }
        return out
