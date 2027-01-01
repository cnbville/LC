"""The live tutor when things go wrong: every failure is explained, nothing is lost, every call is counted,
and the monthly limit holds. Claude's server is played by a mock transport, so no key and no network."""

import json
from collections import deque

import anthropic
import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from polyglot.adapters.demo import demo_responder
from polyglot.adapters.llm import AnthropicLLM, LLMError, ScriptedLLM
from polyglot.api import create_app
from polyglot.config import Settings
from polyglot.trouble import TROUBLE

USAGE = {"input_tokens": 1000, "output_tokens": 1000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
COST = 0.024  # that usage on Opus 5.6


def message(text="{}", stop="end_turn", **usage):
    return httpx.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_sequence": None,
        "content": [{"type": "text", "text": text}] if text else [], "stop_reason": stop, "usage": {**USAGE, **usage}})


def error(status, kind, code=None):
    err = {"type": kind, "message": f"what {kind} says"}
    if code:
        err["details"] = {"error_code": code}
    return httpx.Response(status, json={"type": "error", "error": err, "request_id": "req_1"})


def llm(*answers):
    """An adapter whose server gives these answers in turn. An exception is raised instead of answered."""
    queue = deque(answers)

    def handler(request):
        a = queue.popleft()
        if isinstance(a, type):
            raise a("no route", request=request)
        return a

    client = anthropic.Anthropic(api_key="test", max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    return AnthropicLLM("claude-opus-5-6", client=client)


def ask(m):
    return m.generate_json(system="s", messages=[{"role": "user", "content": "hi"}], schema={"type": "object"})


@pytest.mark.parametrize("answer, kind", [
    (error(401, "authentication_error"), "key"),
    (error(402, "billing_error"), "credit"),
    (error(429, "rate_limit_error", "enforced_spend_limit_reached"), "credit"),
    (error(403, "permission_error"), "model"),
    (error(404, "not_found_error"), "model"),
    (error(429, "rate_limit_error"), "busy"),
    (error(500, "api_error"), "busy"),
    (error(529, "overloaded_error"), "busy"),
    (error(400, "invalid_request_error"), "request"),
    (httpx.ConnectError, "offline"),
    (httpx.ReadTimeout, "slow"),
    (message("", stop="refusal"), "declined"),
])
def test_each_failure_gets_its_own_name(answer, kind):
    with pytest.raises(LLMError) as e:
        ask(llm(answer))
    assert e.value.kind == kind and kind in TROUBLE


def test_no_sign_in_is_said_and_looked_for_again(monkeypatch, tmp_path):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))
    m = AnthropicLLM("claude-opus-5-6")
    assert not m.ready()
    with pytest.raises(LLMError) as e:
        ask(m)
    assert e.value.kind == "sign_in"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")  # signed in while the app was running
    assert m.ready()


def test_an_answer_that_misses_the_schema_is_asked_for_again_and_paid_for():
    res = ask(llm(message('{"a": ', stop="schema_enforcement_failed"), message('{"a": 1}')))
    assert res.data == {"a": 1} and res.cost_usd == pytest.approx(2 * COST)
    for bad in (message('{"a": ', stop="schema_enforcement_failed"), message('{"a": ', stop="max_tokens"), message("not json")):
        with pytest.raises(LLMError) as e:
            ask(llm(bad, bad))
        assert e.value.kind == "output" and e.value.cost_usd == pytest.approx(2 * COST)


def test_a_fallback_answer_is_priced_per_model():
    share = {"input_tokens": 1000, "output_tokens": 1000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    res = ask(llm(message('{"a": 1}', iterations=[
        {"type": "message", "model": "claude-opus-5-6", **share, "output_tokens": 0},
        {"type": "fallback_message", "model": "claude-opus-4-8", **share}])))
    assert res.cost_usd == pytest.approx(0.004 + 0.030)


# ------------------------------------------------------------------ the app around it
class Flaky(ScriptedLLM):
    """The offline tutor, which fails with `kind` on the calls whose number is in `on`."""

    def __init__(self, on=(), kind="offline", cost=0.0):
        super().__init__(demo_responder)
        self.on, self.kind, self.cost, self.n = set(on), kind, cost, 0

    def generate_json(self, **kw):
        self.n += 1
        if self.n in self.on:
            raise LLMError(self.kind, "what the server said", self.cost, "claude-opus-5-6")
        res = super().generate_json(**kw)
        res.cost_usd = self.cost
        return res


@pytest.fixture
def app(tmp_path):
    def make(model, **kw):
        cfg = Settings(database_url=f"sqlite:///{tmp_path / 't.db'}", llm_provider="scripted", **kw)
        c = TestClient(create_app(cfg, llm=model))
        lid = c.post("/api/learners", json={"name": "Ana"}).json()["id"]
        from polyglot.db import Learner, make_session_factory
        with make_session_factory(cfg.database_url)() as s:
            s.get(Learner, lid).placed = True
            s.commit()
        return c, lid
    return make


def test_a_session_that_cannot_start_leaves_nothing_behind(app):
    c, lid = app(Flaky(on=[1]))
    r = c.post(f"/api/learners/{lid}/sessions")
    said = r.json()["detail"]
    assert r.status_code == 503 and said["kind"] == "offline" and said["retry"] and said["title"] and said["text"]
    assert c.get(f"/api/learners/{lid}/open-session").json() == {"session": None}
    assert c.post(f"/api/learners/{lid}/sessions").json()["messages"]  # trying again just works


def finish_a_word(c, sid):
    for text in ["she greets me", "it means bye, because she is leaving", "ok", "hm", "again", "last try"]:
        r = c.post(f"/api/sessions/{sid}/messages", json={"text": text}).json()
        if r.get("more"):
            return r
    raise AssertionError("the word never ended")


def test_the_answer_comes_first_and_the_next_scene_after_it(app):
    model = Flaky()
    c, lid = app(model)
    first = c.post(f"/api/learners/{lid}/sessions").json()
    sid = first["session_id"]
    r = finish_a_word(c, sid)
    assert len(r["messages"]) == 1 and r["finished_item"]
    assert c.get(f"/api/learners/{lid}/open-session").json()["session"]["more"]  # closed the app right here

    model.on = {model.n + 1}
    assert c.post(f"/api/sessions/{sid}/continue").json()["detail"]["kind"] == "offline"
    n = model.n
    scene = c.post(f"/api/sessions/{sid}/continue").json()  # only the scene is asked for again
    assert model.n == n + 1 and scene["messages"] and scene["step"] == "gist" and scene["episode_id"] != first["episode_id"]
    assert not c.get(f"/api/learners/{lid}/open-session").json()["session"]["more"]
    assert c.post(f"/api/sessions/{sid}/continue").json()["messages"] == scene["messages"]  # asked twice: the same scene
    assert model.n == n + 1


def test_an_answer_that_failed_can_be_sent_again(app):
    model = Flaky()
    c, lid = app(model)
    sid = c.post(f"/api/learners/{lid}/sessions").json()["session_id"]
    model.on = {model.n + 1}
    assert c.post(f"/api/sessions/{sid}/messages", json={"text": "she greets me"}).status_code == 503
    turns = c.get(f"/api/learners/{lid}/open-session").json()["session"]["turns"]
    assert [t["role"] for t in turns] == ["tutor"]  # the failed try is not in the conversation
    assert c.post(f"/api/sessions/{sid}/messages", json={"text": "she greets me"}).json()["step"] == "puzzle"


def test_every_call_is_counted_and_the_limit_stops_the_next(app):
    c, lid = app(Flaky(on=[2], cost=0.4), monthly_limit_usd=1.0)
    sid = c.post(f"/api/learners/{lid}/sessions").json()["session_id"]
    c.post(f"/api/sessions/{sid}/messages", json={"text": "hm"})  # fails, but was paid for
    assert c.get("/api/tutor").json()["month"] == {"spent": 0.8, "calls": 2, "limit": 1.0}
    assert c.post(f"/api/sessions/{sid}/messages", json={"text": "hm"}).status_code == 200  # still under, ends over
    r = c.post(f"/api/sessions/{sid}/messages", json={"text": "hm"})
    assert r.status_code == 402 and r.json()["detail"]["kind"] == "limit" and "$1.20 of the $1" in r.json()["detail"]["text"]
    assert c.get("/api/tutor").json()["month"]["calls"] == 3  # the stopped one never left
    assert c.patch("/api/tutor", json={"monthly_limit_usd": 5}).json()["limit"] == 5
    assert c.post(f"/api/sessions/{sid}/messages", json={"text": "hm"}).status_code == 200
    assert c.patch("/api/tutor", json={"monthly_limit_usd": 0}).json()["limit"] == 0  # no limit
    assert c.post(f"/api/sessions/{sid}/hint").status_code == 200


def test_last_month_does_not_count(app, tmp_path):
    from datetime import timedelta

    from polyglot.db import Spend, make_session_factory, utcnow

    c, lid = app(Flaky(), monthly_limit_usd=1.0)
    with make_session_factory(f"sqlite:///{tmp_path / 't.db'}")() as s:
        s.add(Spend(cost_usd=50, at=utcnow().replace(day=1, hour=0, minute=0) - timedelta(minutes=5)))
        s.commit()
    assert c.get("/api/tutor").json()["month"]["spent"] == 0
    assert c.post(f"/api/learners/{lid}/sessions").status_code == 200


def test_a_scene_with_a_grammar_slip_is_sent_back(app):
    def slippy(system, messages, schema):
        out = demo_responder(system, messages, schema)
        if "scene_lines" in out and "should be" not in json.dumps(messages, ensure_ascii=False):
            out["papiamentu_lines"] = ["Mi ta tin un kas grandi."]
        return out

    model = ScriptedLLM(slippy)
    c, lid = app(model)
    c.post(f"/api/learners/{lid}/sessions")
    assert '"ta tin" should be "tin"' in model.calls[1]["messages"][-1]["content"] and len(model.calls) == 2


def test_the_kept_conversation_moves_in_steps():
    """So that most calls begin exactly like the one before, and are read from the cache."""
    from types import SimpleNamespace

    from polyglot.engine.loop import HISTORY_MESSAGES, HISTORY_STEP, Tutor

    starts = []
    for turns in range(60):
        log = [{"role": r, "content": f"{r}{i}"} for i in range(turns) for r in ("user", "assistant")]
        kept = Tutor._history(None, SimpleNamespace(transcript=log))
        assert len(kept) == len(log) if len(log) <= HISTORY_MESSAGES else HISTORY_MESSAGES <= len(kept) < HISTORY_MESSAGES + HISTORY_STEP
        starts.append(kept[0]["content"] if kept else "")
    changes = sum(a != b for a, b in zip(starts[1:], starts[2:]))
    assert changes == 3  # in 59 turns


def test_the_weekly_notes_can_be_written_from_the_app(app):
    c, lid = app(Flaky(on=[2], cost=0.1))
    r = c.post(f"/api/learners/{lid}/notes")
    assert r.status_code == 409 and "nothing to learn from" in r.json()["detail"]
    c.post(f"/api/learners/{lid}/sessions")
    assert c.post(f"/api/learners/{lid}/notes").json()["detail"]["kind"] == "offline"
    notes = c.post(f"/api/learners/{lid}/notes").json()["teaching_notes"]
    assert "What works" in notes and c.get(f"/api/learners/{lid}/profile").json()["teaching_notes"] == notes
    assert c.get("/api/tutor").json()["month"]["calls"] == 3
