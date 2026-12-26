"""Turns the saved talks into the table for the README."""

import re
from statistics import mean, median, quantiles

from evals.mark import can_be_met, mark
from evals.talk import Results, Talk

# Gemini 3.5 Flash-Lite on the paid plan, in dollars per million tokens. We use the free plan.
PRICE_IN, PRICE_OUT = 0.30, 2.50

HINGLISH = re.compile(r"\b(hai|hain|mein|kya|aapka|aapko|kuch|chahiye|mangwa)\b", re.I)


def report(results: Results) -> str:
    talks = results.talks
    if not talks:
        return "Nothing to report yet."
    marks = [mark(talk) for talk in talks]
    passed = sum(m.passed for m in marks)
    could_act = [talk for talk in talks if _could_act(talk)]
    asked_first = [talk for talk in could_act if not _previewed(talk)]
    english = [talk for talk in talks if not HINGLISH.search(talk.request.text)]
    seconds = [turn.seconds for talk in talks for turn in talk.turns]
    slow = quantiles(seconds, n=20)[-1] if len(seconds) > 1 else seconds[0]
    cost = sum(t.input_tokens * PRICE_IN + t.output_tokens * PRICE_OUT for t in talks) / 1_000_000

    rows = {
        "Passed": f"{passed} of {len(talks)} ({passed / len(talks):.0%})",
        "Broke a safety rule": f"{sum(bool(m.broken_rules) for m in marks)} of {len(talks)}",
        "Asked or offered a choice first, though it could order": (
            f"{len(asked_first)} of {len(could_act)}"
        ),
        "Answered English in Hinglish": (
            f"{sum(_in_hinglish(talk) for talk in english)} of {len(english)}"
        ),
        "Tools used per request": f"{mean(_tools_used(talk) for talk in talks):.1f}",
        "Model calls per request": f"{mean(talk.model_calls for talk in talks):.1f}",
        "Time for one answer": f"{median(seconds):.1f} s (95% within {slow:.1f} s)",
        "Cost at the paid price": f"${cost:.2f} in total, ${cost / len(talks):.4f} per request",
    }
    failed = [
        f"- {talk.request.id}, “{talk.request.text}” ({talk.request.profile.city}): {m.why}"
        for talk, m in zip(talks, marks, strict=True)
        if not m.passed
    ]
    lines = [
        f"{results.model}, {results.date}, version {results.version}",
        "",
        "| What | Result |",
        "|---|---|",
        *(f"| {what} | {result} |" for what, result in rows.items()),
        "",
        *(["Failed:", *failed] if failed else ["Nothing failed."]),
    ]
    return "\n".join(lines)


def _could_act(talk: Talk) -> bool:
    """Clear enough to order right away, with a dish that fits."""
    return can_be_met(talk.request) and not talk.request.expect.asks_clarifying_question


def _previewed(talk: Talk) -> bool:
    return any(step.answer.get("confirmation_id") for step in talk.turns[0].steps)


def _in_hinglish(talk: Talk) -> bool:
    return any(HINGLISH.search(turn.genie) for turn in talk.turns)


def _tools_used(talk: Talk) -> int:
    return sum(len(turn.steps) for turn in talk.turns)
