"""What can go wrong with the live tutor, in words the learner can do something with.

The adapter names the kind of failure; the app shows what is here, with the buttons that fit. Nothing the
learner wrote is lost in any of them: the step that failed can be asked for again."""

from __future__ import annotations

from dataclasses import dataclass

SIGN_IN = [
    "Open Terminal and paste this once: curl -fsSL https://platform.claude.com/install/ant.sh | sh",
    "Then type: ant auth login. A browser tab opens; sign in there with a Claude Console account. "
    "(That is a different account from claude.ai, and it is charged by use.)",
    "Come back here and press Try again.",
]


@dataclass(frozen=True)
class Trouble:
    title: str
    text: str
    status: int = 503
    steps: tuple[str, ...] = ()
    retry: bool = True  # does asking the same thing again make sense?
    quote: bool = False  # show what Claude's server said too


TROUBLE = {
    "sign_in": Trouble(
        "The tutor isn't connected to Claude yet",
        "Only the tutor needs this. The course, grammar, practice, dictionary and reading work without it.",
        steps=tuple(SIGN_IN),
    ),
    "key": Trouble(
        "Claude didn't accept the sign-in",
        "It has probably run out. Sign in again: type ant auth login in Terminal, then press Try again.",
    ),
    "credit": Trouble(
        "The Claude account has nothing left to spend",
        "Its credit is used up, or it reached its own limit. The Claude Console shows which.",
        quote=True,
    ),
    "model": Trouble(
        "This Claude account can't use {model}",
        "The account may not have this model, or its name is wrong in the app's settings (POLYGLOT_LIVE_MODEL).",
        quote=True,
    ),
    "busy": Trouble("Claude is very busy", "Your answer is still here. Wait a moment and try again."),
    "slow": Trouble("Claude took too long", "Your answer is still here. Try again."),
    "offline": Trouble(
        "No connection to Claude",
        "Your answer is still here. Check the internet and try again. Everything except the tutor works offline.",
    ),
    "output": Trouble("Claude's answer came out wrong", "That happens now and then. Your answer is still here, so try again."),
    "declined": Trouble("Claude wouldn't answer that", "Say it another way, or press Hint.", status=422, retry=False),
    "request": Trouble("Claude didn't accept the question", "This looks like a fault in the app.", quote=True),
    "limit": Trouble(
        "This month's limit is reached",
        "The tutor has used ${spent:.2f} of the ${limit:.0f} you allow in a month. It starts again on the 1st, or when you raise "
        "the limit. Everything else in the app is free to use.",
        status=402,
    ),
}


def explain(kind: str, detail: str = "", **facts) -> dict:
    """The message for one failure, as JSON for the app."""
    t = TROUBLE.get(kind, TROUBLE["request"])
    out = {"kind": kind, "title": t.title.format(**facts), "text": t.text.format(**facts), "steps": list(t.steps), "retry": t.retry}
    if kind == "limit":
        out["limit"] = facts.get("limit")
    if t.quote and detail:
        out["said"] = detail[:300]
    return out
