"""The connection to the AI model.

The rest of Genie only knows `Model`: hand it the chat, get back one reply. So the tests can
plug in a fake one.
"""

import logging
from asyncio import sleep
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from time import monotonic
from typing import Any, Protocol

import httpx2
from google import genai
from google.genai import errors, types

log = logging.getLogger(__name__)

ANSWER_WITHIN = 30_000  # milliseconds of silence before we give up
LONGEST_REPLY = 2048  # tokens, thinking included
LONGEST_WAIT = 60  # seconds, when Gemini says we asked too often

TRY_AGAIN = "Genie couldn't think of an answer just now. Please try again."
TOO_BUSY = "Genie is talking to a lot of people. Please wait a minute and try again."
DONE_FOR_TODAY = "Genie has used up its free answers for today. Please come back tomorrow."

SendWords = Callable[[str], Awaitable[None]]


class ModelUnavailable(Exception):
    """No usable reply. The message is safe to show to the user."""


class UsedUp(ModelUnavailable):
    """This model has no free answers left today."""


class Busy(ModelUnavailable):
    """This model got too many questions this minute."""


@dataclass
class Reply:
    message: types.Content  # keep it exactly as it is: it may hold a hidden signature
    model: str
    input_tokens: int
    output_tokens: int
    seconds: float
    is_backup: bool = False  # the main model had reached a limit

    @property
    def tool_calls(self) -> list[types.FunctionCall]:
        """The tools the model wants to use. Empty when it is talking to the user."""
        return [part.function_call for part in self.message.parts or [] if part.function_call]


class Model(Protocol):
    async def ask(
        self,
        instructions: str,
        messages: Sequence[types.Content],
        tools: Sequence[types.FunctionDeclaration],
        on_words: SendWords,
    ) -> Reply:
        """Get the next reply. on_words gets each piece of text as soon as it arrives."""
        ...


class GeminiModel:
    def __init__(
        self,
        key: str,
        name: str,
        waits_its_turn: bool = True,  # False when a backup can answer at once
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._name = name
        self._waits_its_turn = waits_its_turn
        self._gemini = genai.Client(
            api_key=key,
            http_options=types.HttpOptions(
                timeout=ANSWER_WITHIN,
                # One more try after a short hiccup. Asking too often (429) is handled below.
                retry_options=types.HttpRetryOptions(
                    attempts=2, http_status_codes=[500, 502, 503, 504]
                ),
                async_client_args={"transport": transport} if transport else None,
            ),
        ).aio

    async def ask(
        self,
        instructions: str,
        messages: Sequence[types.Content],
        tools: Sequence[types.FunctionDeclaration],
        on_words: SendWords,
    ) -> Reply:
        config = types.GenerateContentConfig(
            system_instruction=instructions,
            tools=[types.Tool(function_declarations=list(tools))],
            # We run the tools ourselves, so that our code can say no.
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
            max_output_tokens=LONGEST_REPLY,
        )
        try:
            try:
                return await self._ask_once(messages, config, on_words)
            except errors.ClientError as error:
                if not self._waits_its_turn:
                    raise
                await _wait_our_turn(error)
                return await self._ask_once(messages, config, on_words)
        except errors.APIError as error:
            log.warning("Gemini said no: %s %s", error.code, error.status)
            raise _explain(error) from error
        except httpx2.TransportError as error:
            log.warning("Gemini can't be reached: %s", type(error).__name__)
            raise ModelUnavailable(TRY_AGAIN) from error

    async def close(self) -> None:
        await self._gemini.aclose()

    async def _ask_once(
        self,
        messages: Sequence[types.Content],
        config: types.GenerateContentConfig,
        on_words: SendWords,
    ) -> Reply:
        started = monotonic()
        parts: list[types.Part] = []
        used = types.GenerateContentResponseUsageMetadata()
        finish = None
        async for piece in await self._gemini.models.generate_content_stream(
            model=self._name, contents=list(messages), config=config
        ):
            used = piece.usage_metadata or used
            if not piece.candidates:
                continue
            finish = piece.candidates[0].finish_reason or finish
            content = piece.candidates[0].content
            for part in (content and content.parts) or []:
                parts.append(part)
                if part.text and not part.thought:
                    await on_words(part.text)

        cut_off = finish == types.FinishReason.MAX_TOKENS
        if cut_off or not any(part.text or part.function_call for part in parts):
            log.warning("Gemini gave no usable reply: %s", finish)
            raise ModelUnavailable(TRY_AGAIN)
        return Reply(
            message=types.Content(role="model", parts=parts),
            model=self._name,
            input_tokens=used.prompt_token_count or 0,
            output_tokens=(used.candidates_token_count or 0) + (used.thoughts_token_count or 0),
            seconds=round(monotonic() - started, 2),
        )


# --- Asking too often ---


async def _wait_our_turn(error: errors.ClientError) -> None:
    """Wait as long as Gemini asks, if that is short. Otherwise pass the error on."""
    seconds = _detail(error, "RetryInfo").get("retryDelay", "").removesuffix("s")
    if error.code != 429 or _is_daily(error) or not seconds or float(seconds) > LONGEST_WAIT:
        raise error
    await sleep(float(seconds))


def _explain(error: errors.APIError) -> ModelUnavailable:
    if error.code != 429:
        return ModelUnavailable(TRY_AGAIN)
    return UsedUp(DONE_FOR_TODAY) if _is_daily(error) else Busy(TOO_BUSY)


def _is_daily(error: errors.APIError) -> bool:
    return "PerDay" in str(_detail(error, "QuotaFailure"))


def _detail(error: errors.APIError, kind: str) -> dict[str, Any]:
    """One of the extra notes that Google adds to an error, or nothing."""
    try:
        notes: list[dict[str, Any]] = error.details["error"]["details"]
        return next(note for note in notes if note["@type"].endswith(kind))
    except (KeyError, TypeError, StopIteration):
        return {}
