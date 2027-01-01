"""All tunable settings in one place. Every value can be overridden by an environment
variable named POLYGLOT_<NAME> (for example POLYGLOT_LIVE_MODEL=claude-sonnet-5-6)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent


@dataclass
class Settings:
    # Storage. SQLite for the personal phase; any SQLAlchemy URL works (postgresql+psycopg://...).
    database_url: str = f"sqlite:///{ROOT.parent / 'polyglot.db'}"
    language_pack: str = "papiamentu_cw"

    # Models (swappable behind the LLM adapter). Week one runs Opus 5.6 live, as the design's
    # one-week comparison; switch to claude-sonnet-5-6 (about half the cost) with one setting.
    llm_provider: str = "anthropic"  # "anthropic" or "scripted" (offline, for tests/demo)
    live_model: str = "claude-opus-5-6"
    live_effort: str = "medium"
    review_model: str = "claude-opus-5-6"
    review_use_batch: bool = True
    # What the live tutor may cost in a calendar month, in USD. 0 = no limit. The app can change it.
    monthly_limit_usd: float = 30.0

    # Teaching defaults (design doc, "Defaults to fine-tune").
    success_band_low: float = 0.70
    success_band_high: float = 0.85
    mastery_contexts: int = 3
    mastery_days: int = 2
    grammar_trigger_errors: int = 3
    break_minutes: int = 12

    # Strategy learner.
    reward_retention: float = 0.60
    reward_engagement: float = 0.25
    reward_rating: float = 0.15
    explore_rate: float = 0.20
    dials_tested_at_once: int = 2
    strategy_start_after_days: int = 14

    # Placement staircase.
    placement_start_level: float = 1.0
    placement_start_step: float = 4.0
    placement_max_probes: int = 15

    # Optional shared secret for the web app if it is exposed beyond your own machine.
    access_token: str = ""

    extra: dict = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "Settings":
        s = cls()
        for f in fields(cls):
            if f.name == "extra":
                continue
            raw = os.environ.get(f"POLYGLOT_{f.name.upper()}")
            if raw is None:
                continue
            current = getattr(s, f.name)
            if isinstance(current, bool):
                val = raw.lower() in ("1", "true", "yes", "on")
            elif isinstance(current, int):
                val = int(raw)
            elif isinstance(current, float):
                val = float(raw)
            else:
                val = raw
            setattr(s, f.name, val)
        return s


settings = Settings.from_env()
