"""The learner profile: per-item mastery, scheduling, hint dependence, and the success band.
Performance alone sets the level; there is no age or level setting."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import Settings
from ..db import Learner, LearnerItem, utcnow
from ..langpack import LanguagePack
from .strategy import SPACING_DAYS

# How much each kind of evidence counts. Picking from a list never counts on its own.
CREDIT = {
    "unprompted_use": 1.0,  # used it in a later task where it was needed but not given
    "transfer": 0.9,  # understood it in a new context with no hints
    "explained": 0.7,  # explained or paraphrased it in their own words
}


LEVEL_KNOWN = 15  # words and patterns worked out in lessons before the tutor takes the learner's level from the course
USABLE = 0.25  # mastery after one successful first meeting; a failed first check drops below it
LEVEL_REACHED = 0.8  # share of a level's items that must be known before the level counts


def puzzle_credit(rungs_needed: int, reasoning_shown: bool) -> float:
    """Working an item out: full credit only with reasoning, less for each hint rung."""
    base = 0.8 if reasoning_shown else 0.5
    return max(0.1, base - 0.12 * rungs_needed)


class Profile:
    def __init__(self, db: Session, settings: Settings):
        self.db = db
        self.s = settings

    def get(self, learner: Learner, item_id: str, create: bool = True) -> LearnerItem | None:
        li = self.db.scalars(
            select(LearnerItem).where(LearnerItem.learner_id == learner.id, LearnerItem.item_id == item_id)
        ).first()
        if li is None and create:
            li = LearnerItem(learner_id=learner.id, item_id=item_id)
            self.db.add(li)
            self.db.flush()
        return li

    def known(self, learner: Learner, threshold: float = 0.5) -> list[LearnerItem]:
        return list(
            self.db.scalars(
                select(LearnerItem).where(LearnerItem.learner_id == learner.id, LearnerItem.mastery >= threshold)
            )
        )

    def usable(self, learner: Learner) -> list[LearnerItem]:
        """Items worked out at least once and not failed since. Scenes may use them and later items
        may build on them. `known` is stricter: it also needs a passed check on a later day, and
        only that counts for the level."""
        return self.known(learner, USABLE)

    def knows_level(self, learner: Learner) -> bool:
        """The tutor's first session finds the level. Whoever is well into the course has shown it already."""
        return bool(learner.placed) or len(self.usable(learner)) >= LEVEL_KNOWN

    def all(self, learner: Learner) -> list[LearnerItem]:
        return list(self.db.scalars(select(LearnerItem).where(LearnerItem.learner_id == learner.id)))

    def due(self, learner: Learner) -> list[LearnerItem]:
        now = utcnow()
        rows = self.db.scalars(
            select(LearnerItem).where(
                LearnerItem.learner_id == learner.id,
                LearnerItem.next_due.is_not(None),
                LearnerItem.next_due <= now,
            )
        ).all()
        return sorted(rows, key=lambda r: r.next_due)

    def record(
        self,
        learner: Learner,
        item_id: str,
        *,
        credit: float,
        context: str,
        rungs: int,
        spacing: str,
        success: bool,
        error_tag: str | None = None,
        advance: bool = True,
        band: bool = True,
    ) -> LearnerItem:
        """advance=False: a second success on the same day (inside one lesson) counts for mastery but
        does not push the next check further out; only a success on a later day should.
        band=False: it says nothing about how hard tasks should be, like the twenty words of a text."""
        li = self.get(learner, item_id)
        li.mastery = round(li.mastery + 0.45 * (credit - li.mastery), 4)
        li.hint_history = ([rungs] + list(li.hint_history))[:10]
        if success:
            ctxs = set(li.contexts) | {context}
            li.contexts = sorted(ctxs)
            day = utcnow().date().isoformat()
            if day not in li.days_correct:
                li.days_correct = list(li.days_correct) + [day]
            if advance or li.spacing_stage == 0:
                li.spacing_stage = min(li.spacing_stage + 1, len(SPACING_DAYS[spacing]) - 1)
        else:
            li.spacing_stage = 0
        if error_tag:
            counts = dict(li.error_counts)
            counts[error_tag] = counts.get(error_tag, 0) + 1
            li.error_counts = counts
        gap = SPACING_DAYS[spacing][max(0, li.spacing_stage - 1) if success else 0]
        li.next_due = utcnow() + timedelta(days=gap)
        li.mastered = (
            len(li.contexts) >= self.s.mastery_contexts
            and len(li.days_correct) >= self.s.mastery_days
            and li.mastery >= 0.7
        )
        if band:
            self.push_result(learner, success)
        return li

    def update_skill(self, learner: Learner, skill: str, assessment: dict) -> None:
        """Skills are scored separately: someone can follow songs well and still speak like a beginner."""
        if skill == "writing":
            score = 1.0 if assessment.get("used_target_correctly") else 0.0
        else:
            score = {"correct": 1.0, "partial": 0.6}.get(assessment.get("verdict"), 0.0)
        skills = dict(learner.skills or {})
        skills[skill] = round(skills.get(skill, 0.0) + 0.15 * (score - skills.get(skill, 0.0)), 3)
        learner.skills = skills

    def update_level(self, learner: Learner, pack: LanguagePack) -> None:
        """Raise the level as the course is learned: a level counts as reached when most of its
        items are known, and the one after it adds its known share as the decimal. It never goes
        down here; bad stretches are handled by the difficulty offset and the delayed checks."""
        known = {li.item_id for li in self.known(learner)}
        level = 0.0
        for n in sorted({i.difficulty for i in pack.items.values()}):
            ids = [i.id for i in pack.items.values() if i.difficulty == n]
            share = sum(i in known for i in ids) / len(ids)
            if share < LEVEL_REACHED:
                level += share
                break
            level = float(n)
        learner.level = max(learner.level or 0.0, round(level, 1))

    def push_result(self, learner: Learner, success: bool) -> None:
        learner.recent_results = (list(learner.recent_results) + [bool(success)])[-20:]

    def success_rate(self, learner: Learner) -> float | None:
        r = learner.recent_results
        if len(r) < 5:
            return None
        return sum(r) / len(r)

    def difficulty_offset(self, learner: Learner) -> int:
        """Keep the learner in the 70-85% band: harder above it, easier below it."""
        rate = self.success_rate(learner)
        if rate is None:
            return 0
        if rate > self.s.success_band_high:
            return 1
        if rate < self.s.success_band_low:
            return -1
        return 0

    def hint_dependence(self, learner: Learner) -> float:
        rows = [h for li in self.all(learner) for h in li.hint_history[:3]]
        return round(sum(rows) / len(rows), 2) if rows else 0.0

    def grammar_due(self, li: LearnerItem) -> str | None:
        """An error tag that repeated often enough to earn one short contrast."""
        for tag, n in li.error_counts.items():
            if n >= self.s.grammar_trigger_errors:
                return tag
        return None
