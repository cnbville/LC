"""Checks the exact request the Claude adapter sends, without network or a key."""

import json

import anthropic
import httpx2 as httpx

from polyglot.adapters.llm import AnthropicLLM


def test_request_shape_and_parsing():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["beta"] = request.headers.get("anthropic-beta")
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-6",
                "content": [{"type": "text", "text": json.dumps({"verdict": "correct"})}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 2000, "output_tokens": 500, "cache_read_input_tokens": 6000, "cache_creation_input_tokens": 0},
            },
        )

    client = anthropic.Anthropic(api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    llm = AnthropicLLM("claude-opus-5-6", effort="medium", client=client)
    res = llm.generate_json(system="sys", messages=[{"role": "user", "content": "hi"}], schema={"type": "object"})
    body = seen["body"]
    assert res.data == {"verdict": "correct"}
    assert round(res.cost_usd, 4) == 0.0192
    assert body["model"] == "claude-opus-5-6"
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in seen["beta"]
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "thinking" not in body and "temperature" not in body
