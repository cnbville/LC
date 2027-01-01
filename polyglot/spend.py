"""What the live tutor costs, and the monthly limit that stops it.

Every call is written down with its cost, also one that failed half way. Once the month's total reaches the
limit, no new call is made until the next month or until the limit is raised. A call that has started is
finished, so the total can end a few cents over."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .adapters.llm import LLM, LLMError, LLMResult
from .config import Settings
from .db import AppSetting, Spend, utcnow

LIMIT_KEY = "monthly_limit_usd"


class Metered:
    """A model that remembers what its calls cost."""

    def __init__(self, llm: LLM):
        self.llm = llm
        self.calls: list[tuple[str, float]] = []  # (model, cost)

    def ready(self) -> bool:
        return self.llm.ready()

    def generate_json(self, **kw) -> LLMResult:
        try:
            res = self.llm.generate_json(**kw)
        except LLMError as e:
            if e.cost_usd:
                self.calls.append((e.model, e.cost_usd))
            raise
        self.calls.append((res.model, res.cost_usd))
        return res


class Purse:
    def __init__(self, db: Session, settings: Settings):
        self.db = db
        self.settings = settings

    @property
    def limit(self) -> float:
        """USD per calendar month; 0 means no limit."""
        row = self.db.get(AppSetting, LIMIT_KEY)
        return float(row.value["usd"]) if row else self.settings.monthly_limit_usd

    @limit.setter
    def limit(self, usd: float) -> None:
        self.db.merge(AppSetting(key=LIMIT_KEY, value={"usd": usd}))

    def _month(self, now: datetime | None = None) -> datetime:
        return (now or utcnow()).replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def month(self) -> dict:
        spent, calls = self.db.execute(select(func.sum(Spend.cost_usd), func.count()).where(Spend.at >= self._month())).one()
        return {"spent": round(spent or 0.0, 4), "calls": calls, "limit": self.limit}

    def check(self) -> None:
        m = self.month()
        if m["limit"] and m["spent"] >= m["limit"]:
            raise LLMError("limit")

    def add(self, calls: list[tuple[str, float]], what: str = "tutor") -> None:
        self.db.add_all(Spend(what=what, model=model, cost_usd=cost) for model, cost in calls)
