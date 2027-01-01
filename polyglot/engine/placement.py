"""Placement from zero or from fluent: a normal session that starts easy and climbs fast.
Each success raises the level by a big step; the first failure halves the step. It settles
within about 10 to 15 exchanges, the same idea computer-adaptive tests use."""

from __future__ import annotations

from ..config import Settings
from ..db import Learner
from ..langpack import LanguagePack


class Placement:
    def __init__(self, pack: LanguagePack, settings: Settings):
        self.pack = pack
        self.s = settings

    def start(self, learner: Learner) -> None:
        learner.placement_state = {
            "level": self.s.placement_start_level,
            "step": self.s.placement_start_step,
            "probes": 0,
            "failed_once": False,
            "history": [],
        }

    def current_level(self, learner: Learner) -> int:
        return max(1, min(10, round(learner.placement_state["level"])))

    def probe_item(self, learner: Learner) -> str:
        """An item at the current level that has not been probed yet."""
        level = self.current_level(learner)
        seen = {h["item"] for h in learner.placement_state["history"]}
        candidates = [i for i in self.pack.items_by_difficulty() if i.id not in seen]
        candidates.sort(key=lambda i: (abs(i.difficulty - level), i.difficulty))
        return candidates[0].id

    def update(self, learner: Learner, item_id: str, success: bool) -> bool:
        """Record one probe. Returns True when placement is finished."""
        st = dict(learner.placement_state)
        st["history"] = list(st["history"]) + [{"item": item_id, "level": st["level"], "ok": success}]
        st["probes"] += 1
        if success:
            st["level"] = min(10.0, st["level"] + st["step"])
            if st["failed_once"]:
                st["step"] = max(0.5, st["step"] / 2)
        else:
            st["failed_once"] = True
            st["step"] = max(0.5, st["step"] / 2)
            st["level"] = max(0.0, st["level"] - st["step"])
        if self._at_zero(st):
            st["level"] = 0.0
        learner.placement_state = st
        done = self.settled(st)
        if done:
            learner.level = round(max(0.0, st["level"]), 1)
            learner.placed = True
        return done

    @staticmethod
    def _at_zero(st: dict) -> bool:
        """A total beginner who fails the very first probes is placed at zero quickly."""
        first = st["history"][:3]
        return len(first) == 3 and not any(h["ok"] for h in first)

    def settled(self, st: dict) -> bool:
        return st["probes"] >= self.s.placement_max_probes or (st["failed_once"] and st["step"] <= 0.5 and st["probes"] >= 6) or self._at_zero(st)

    def assumed_known(self, learner: Learner) -> list[str]:
        """Items clearly below the level the test found. Probably known, but nobody has asked. The tutor goes by them and
        asks about a few each session; they are never written down as learned, because a handful of questions is no
        reason to call a lesson done."""
        st = learner.placement_state or {}
        if not st.get("history") or not self.settled(st):
            return []
        missed = {h["item"] for h in st["history"] if not h["ok"]}
        return [i.id for i in self.pack.items_by_difficulty() if i.difficulty <= st["level"] - 1 and i.id not in missed]
