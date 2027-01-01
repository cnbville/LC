"""Model adapter. The teaching engine only ever calls `LLM.generate_json`, so swapping
Claude for another provider is a new class behind this interface."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

log = logging.getLogger(__name__)

# USD per million tokens: (input, cached input, output). A cache write costs 1.25 x the input price.
# The older models are here because a fallback can answer in place of the chosen one.
PRICES = {
    "claude-fable-5-2": (8.00, 0.20, 40.00),
    "claude-opus-5-6": (4.00, 0.20, 20.00),
    "claude-opus-5-5": (4.00, 0.20, 20.00),
    "claude-opus-5": (5.00, 0.50, 25.00),
    "claude-opus-4-8": (5.00, 0.50, 25.00),
    "claude-sonnet-5-6": (2.00, 0.10, 10.00),
    "claude-sonnet-5-5": (2.00, 0.10, 10.00),
    "claude-sonnet-5": (2.00, 0.20, 10.00),
    "claude-haiku-5-5": (0.10, 0.01, 0.50),
}
TIMEOUT = 100.0  # seconds for one try; someone is waiting for the answer
MAX_TOKENS = 16_000  # room for the model's thinking, which counts too; an answer itself is well under 1,500


@dataclass
class LLMResult:
    data: dict
    usage: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    model: str = ""


class LLMError(RuntimeError):
    """No usable answer. `kind` is one of the keys in trouble.py, which has the words for the learner.
    `cost_usd` is what the failed call still cost."""

    def __init__(self, kind: str, detail: str = "", cost_usd: float = 0.0, model: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind, self.detail, self.cost_usd, self.model = kind, detail, cost_usd, model


class LLM(Protocol):
    def generate_json(
        self, *, system: str, messages: list[dict], schema: dict, max_tokens: int = MAX_TOKENS
    ) -> LLMResult: ...

    def ready(self) -> bool:
        """Is there a sign-in to call the model with? Sends nothing."""
        ...


def _prices(model: str) -> tuple[float, float, float]:
    """A dated id counts as its model. An unknown one counts as the dearest, so a spending limit
    stops too early rather than too late."""
    known = [m for m in PRICES if model.startswith(m)]
    return PRICES[max(known, key=len)] if known else max(PRICES.values())


def estimate_cost(model: str, usage: dict) -> float:
    p_in, p_cached, p_out = _prices(model)
    fresh = usage.get("input_tokens", 0) + 1.25 * usage.get("cache_creation_input_tokens", 0)
    cached = usage.get("cache_read_input_tokens", 0)
    out = usage.get("output_tokens", 0)
    return (fresh * p_in + cached * p_cached + out * p_out) / 1_000_000


def _usage(u: Any) -> dict:
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return {k: getattr(u, k, None) or 0 for k in keys}


def response_cost(resp: Any) -> float:
    """What one response cost. When a fallback took over, each model's share is listed on its own."""
    shares = [i for i in getattr(resp.usage, "iterations", None) or [] if i.type in ("message", "fallback_message")]
    if not shares:
        return estimate_cost(resp.model, _usage(resp.usage))
    return sum(estimate_cost(i.model or resp.model, _usage(i)) for i in shares)


class AnthropicLLM:
    """Claude through the official SDK, with structured outputs, prompt caching and
    server-side refusal fallbacks."""

    def __init__(self, model: str, effort: str = "medium", client: Any = None):
        import anthropic

        self.model = model
        self.effort = effort
        self.client = client
        self._anthropic = anthropic

    def _connect(self) -> Any:
        """The client. As long as there is no sign-in it looks again, so signing in works without a restart."""
        if self.client is None:
            try:
                client = self._anthropic.Anthropic(timeout=TIMEOUT)
            except self._anthropic.AnthropicError as e:
                raise LLMError("sign_in", str(e)) from e
            if not (client.api_key or client.auth_token or client.credentials):
                raise LLMError("sign_in")
            self.client = client
        return self.client

    def ready(self) -> bool:
        try:
            return bool(self._connect())
        except LLMError:
            return False

    def _kind(self, e: Exception) -> str:
        """Which kind of failure an SDK error is, from its class (the wording can change)."""
        a = self._anthropic
        for kind, classes in {
            "sign_in": a.CredentialsError,
            "key": a.AuthenticationError,
            "credit": (a.PaymentRequiredError, a.EnforcedSpendLimitReachedError),
            "model": (a.PermissionDeniedError, a.NotFoundError),
            "busy": (a.RateLimitError, a.InternalServerError),  # overloaded is one of the latter
            "slow": a.APITimeoutError,
            "offline": a.APIConnectionError,
        }.items():
            if isinstance(e, classes):
                return kind
        return "request"

    def generate_json(
        self, *, system: str, messages: list[dict], schema: dict, max_tokens: int = MAX_TOKENS
    ) -> LLMResult:
        client, cost, reason = self._connect(), 0.0, ""
        for _attempt in range(2):  # an answer that missed the schema can come out right the second time
            try:
                resp = client.beta.messages.create(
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
            except self._anthropic.AnthropicError as e:
                kind = self._kind(e)
                if kind in ("sign_in", "key"):
                    self.client = None  # look for a new sign-in next time
                raise LLMError(kind, getattr(e, "message", "") or str(e), cost, self.model) from e

            cost += response_cost(resp)
            reason = resp.stop_reason
            if reason == "refusal":
                raise LLMError("declined", "", cost, resp.model)
            if reason != "end_turn":  # schema_enforcement_failed or max_tokens: what came is cut short
                continue
            text = next((b.text for b in reversed(resp.content) if b.type == "text"), "")
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                reason = "invalid JSON"
                continue
            return LLMResult(data=data, usage=_usage(resp.usage), cost_usd=cost, model=resp.model)
        raise LLMError("output", reason, cost, self.model)


class ScriptedLLM:
    """Offline stand-in. `responder(system, messages, schema)` returns the JSON dict.
    Used by the tests and by the no-key demo mode."""

    def __init__(self, responder: Callable[[str, list[dict], dict], dict]):
        self.responder = responder
        self.calls: list[dict] = []

    def ready(self) -> bool:
        return True

    def generate_json(
        self, *, system: str, messages: list[dict], schema: dict, max_tokens: int = MAX_TOKENS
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
