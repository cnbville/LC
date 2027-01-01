"""Offline demo responder: lets the whole app run with no API key (POLYGLOT_LLM_PROVIDER=scripted).
It does not teach well; it only exercises the engine, the UI and the logging."""

from __future__ import annotations

import re

_TARGET = re.compile(r'(?:New target|Target|featuring|features|check of) ?:? "([^"]+)"')


def _target(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m["role"] == "user":
            hit = _TARGET.search(m["content"])
            if hit:
                return hit.group(1)
    return "a"


def demo_responder(system: str, messages: list[dict], schema: dict) -> dict:
    props = schema.get("properties", {})
    if "what_works" in props:
        return {"what_works": ["(demo mode) Answers fast when the scene is about food."], "what_does_not": [], "recurring_mistakes": [],
                "ideas_to_test": ["Longer scenes with two people."], "papiamentu_concerns": []}
    target = _target(messages)
    if "scene_lines" in props:
        lines = [f"Bon dia! Mi tin un palabra nobo pa bo: {target}."]
        return {
            "message": f"(demo mode) Tante Mira sends a voice note: \"{lines[0]}\" What is she talking about?",
            "scene_lines": lines,
            "scene_translation": f"Good morning! I have a new word for you: {target}.",
            "expected_gist": "She has a new word",
            "puzzle_question": f"What do you think '{target}' means, and how can you tell?",
            "expected_target_meaning": f"the meaning of {target}",
            "transfer_line": f"Mi ta bai {target}.",
            "transfer_question": "What does that mean?",
            "expected_transfer": "a sentence with the target",
            "use_prompt": f"Tante Mira: I bo? Usa '{target}' den un frase!",
            "unknown_words_besides_target": [],
            "papiamentu_lines": lines,
        }
    learner = ""
    for m in reversed(messages):
        if m["role"] == "user" and "<learner>" in m["content"]:
            learner = m["content"].split("<learner>", 1)[1].split("</learner>", 1)[0]
            break
    low = learner.lower()
    stuck = "hint button" in low or "no idea" in low or "?" == low.strip()
    verdict = "stuck" if stuck else ("correct" if len(low.strip()) > 1 else "incorrect")
    return {
        "verdict": verdict,
        "reasoning_shown": "because" in low or "pasobra" in low,
        "used_target_correctly": target.split(" ")[0].lower() in low,
        "error_tag": "",
        "learner_request": "more songs" if "song" in low else "",
        "message": "(demo mode) " + ("Here's a hint: look at the first word." if stuck else "Nice. Let's keep going."),
        "papiamentu_lines": [],
    }
