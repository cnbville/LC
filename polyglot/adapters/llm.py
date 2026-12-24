"""Model adapter. The teaching engine only ever calls `LLM.generate_json`, so swapping
Claude for another provider is a new class behind this interface."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

log = logging.getLogger(__name__)

# USD per million tokens: (input, cached input, output). Used for the cost log only.
PRICES = {
    "claude-fable-5-2": (8.00, 0.20, 40.00),
    "claude-opus-5-6": (4.00, 0.20, 20.00),
    "claude-opus-5-5": (4.00, 0.20, 20.00),
    "claude-sonnet-5-6": (2.00, 0.10, 10.00),
    "claude-sonnet-5-5": (2.00, 0.10, 10.00),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
}


@dataclass
class LLMResult:
    data: dict
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    model: str = ""


class LLMError(RuntimeError):
    pass


class LLM(Protocol):
    def generate_json(
        self, *, system: str, messages: list[dict], schema: dict, max_tokens: int = 4000
    ) -> LLMResult: ...


def estimate_cost(model: str, usage: dict) -> float:
    p_in, p_cached, p_out = PRICES.get(model, (0.0, 0.0, 0.0))
    fresh = usage.get("input_tokens", 0) + 1.25 * usage.get("cache_creation_input_tokens", 0)
    cached = usage.get("cache_read_input_tokens", 0)
    out = usage.get("output_tokens", 0)
    return (fresh * p_in + cached * p_cached + out * p_out) / 1_000_000


class AnthropicLLM:
    """Claude through the official SDK, with structured outputs, prompt caching and
    server-side refusal fallbacks."""

    def __init__(self, model: str, effort: str = "medium", client: Any = None):
        import anthropic

        self.model = model
        self.effort = effort
        self.client = client or anthropic.Anthropic()
        self._anthropic = anthropic

    def generate_json(
        self, *, system: str, messages: list[dict], schema: dict, max_tokens: int = 4000
    ) -> LLMResult:
        a = self._anthropic
        last_reason = ""
        for _attempt in range(2):  # a schema_enforcement_failed response can succeed on resend
            try:
                resp = self.client.beta.messages.create(
                    model=self.model,
                    max_tokens=max_tokens,
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    # The system prompt is stable per learner per session, so it caches.
                    system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                    cache_control={"type": "ephemeral"},
                    output_config={
                        "effort": self.effort,
                        "format": {"type": "json_schema", "schema": schema},
                    },
                    messages=messages,
                )
            except a.RateLimitError as e:
                raise LLMError(f"rate limited: {e}") from e
            except a.APIStatusError as e:
                raise LLMError(f"API error {e.status_code}: {e.message}") from e
            except a.APIConnectionError as e:
                raise LLMError(f"connection error: {e}") from e

            last_reason = resp.stop_reason
            if resp.stop_reason == "schema_enforcement_failed":
                continue
            if resp.stop_reason != "end_turn":
                raise LLMError(f"no usable output: stop_reason={resp.stop_reason}")
            text = next((b.text for b in reversed(resp.content) if b.type == "text"), "")
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                raise LLMError("model returned invalid JSON") from e
            u = resp.usage
            usage = {
                "input_tokens": u.input_tokens or 0,
                "output_tokens": u.output_tokens or 0,
                "cache_read_input_tokens": getattr(u, "cache_read_input_tokens", 0) or 0,
                "cache_creation_input_tokens": getattr(u, "cache_creation_input_tokens", 0) or 0,
            }
            return LLMResult(
                data=data, usage=usage, cost_usd=estimate_cost(resp.model, usage), model=resp.model
            )
        raise LLMError(f"no usable output: stop_reason={last_reason}")


class ScriptedLLM:
    """Offline stand-in. `responder(system, messages, schema)` returns the JSON dict.
    Used by the tests and by the no-key demo mode."""

    def __init__(self, responder: Callable[[str, list[dict], dict], dict]):
        self.responder = responder
        self.calls: list[dict] = []

    def generate_json(
        self, *, system: str, messages: list[dict], schema: dict, max_tokens: int = 4000
    ) -> LLMResult:
        self.calls.append({"system": system, "messages": messages, "schema": schema})
        return LLMResult(data=self.responder(system, messages, schema), model="scripted")


def make_llm(provider: str, model: str, effort: str) -> LLM:
    if provider == "anthropic":
        return AnthropicLLM(model=model, effort=effort)
    if provider == "scripted":
        from .demo import demo_responder

        return ScriptedLLM(demo_responder)
    raise ValueError(f"unknown llm provider {provider!r}")
