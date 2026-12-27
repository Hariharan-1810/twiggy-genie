"""A model that says what the test tells it to. Free, fast and the same every time."""

from collections.abc import Callable, Sequence
from typing import Any

from google.genai import types

from app.genie.model import Reply, SendWords


def says(words: str) -> types.Content:
    return types.Content(role="model", parts=[types.Part(text=words)])


def uses(tool: str, **inputs: Any) -> types.Content:
    call = types.FunctionCall(id=f"call-{tool}", name=tool, args=inputs)
    return types.Content(role="model", parts=[types.Part(function_call=call)])


# A function gets the messages so far, for a reply that depends on them.
Script = types.Content | Exception | Callable[[Sequence[types.Content]], types.Content]


class FakeModel:
    """Gives the replies in order. `seen` holds the messages it got at each step."""

    def __init__(self, *replies: Script) -> None:
        self._replies = iter(replies)
        self.seen: list[list[types.Content]] = []
        self.told: list[str] = []  # the instructions at each step

    async def ask(
        self,
        instructions: str,
        messages: Sequence[types.Content],
        tools: Sequence[types.FunctionDeclaration],
        on_words: SendWords,
    ) -> Reply:
        self.seen.append(list(messages))
        self.told.append(instructions)
        reply = next(self._replies)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(messages)
        for part in reply.parts or []:
            if part.text:
                await on_words(part.text)
        return Reply(reply, model="fake", input_tokens=10, output_tokens=5, seconds=0.1)
