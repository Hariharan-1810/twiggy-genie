"""Genie's agent loop: ask the model, run the tools it picks, repeat until it answers."""

from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from google.genai import types

from app.genie.instructions import INSTRUCTIONS
from app.genie.memory import waiting_id
from app.genie.model import Model, ModelUnavailable
from app.genie.tools import Tools, for_model
from app.genie.yes_check import why_not_place

MOST_ROUNDS = 10  # Most messages take 2 to 5. Without a limit, a confused model could go on.
STUCK = "Sorry, I got stuck on that. Could you say it in a different way?"

# Tells the user's screen what is happening: send("words", "Hi"), for example.
Send = Callable[[str, Any], Awaitable[None]]


async def run_turn(
    message: str, history: Sequence[types.Content], model: Model, tools: Tools, send: Send
) -> list[types.Content]:
    """Answer one message from the user. Returns everything said in this turn, to be saved."""

    async def on_words(words: str) -> None:
        await send("words", words)

    waiting = waiting_id(history)
    turn = [_said("user", message)]
    for _ in range(MOST_ROUNDS):
        try:
            reply = await model.ask(INSTRUCTIONS, [*history, *turn], tools.descriptions, on_words)
        except ModelUnavailable as problem:
            await send("error", str(problem))
            turn.append(_said("model", str(problem)))
            return turn

        turn.append(reply.message)
        if not reply.tool_calls:
            return turn

        answers = []
        for call in reply.tool_calls:
            answers.append(await run_tool(call, message, waiting, tools, send))
        turn.append(types.Content(role="user", parts=answers))

    await on_words(STUCK)
    turn.append(_said("model", STUCK))
    return turn


async def run_tool(
    call: types.FunctionCall, message: str, waiting: str | None, tools: Tools, send: Send
) -> types.Part:
    """Run one tool the model asked for, unless it is an order the user didn't agree to."""
    name, inputs = call.name or "", call.args or {}
    await send("tool_started", {"name": name, "inputs": inputs})

    problem = None
    if name == "place_order":
        problem = why_not_place(str(inputs.get("confirmation_id")), waiting, message)
    if problem:
        answer = {"error": problem}
    else:
        answer = await tools.use(name, inputs)

    await send("tool_finished", {"name": name, "answer": answer})
    return _answer_to(call, for_model(answer))


# --- Small helpers ---


def _said(role: str, words: str) -> types.Content:
    """Plain words from the "user" or the "model"."""
    return types.Content(role=role, parts=[types.Part(text=words)])


def _answer_to(call: types.FunctionCall, answer: dict[str, Any]) -> types.Part:
    """A tool's answer, marked with the call it belongs to."""
    return types.Part(
        function_response=types.FunctionResponse(id=call.id, name=call.name, response=answer)
    )
