"""The connection to Gemini, tested against saved answers instead of the real service."""

import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from google.genai import types

from app.genie import model as model_module
from app.genie.model import TOO_BUSY, Busy, GeminiModel, ModelUnavailable, Reply

HELLO = [types.Content(role="user", parts=[types.Part(text="hello")])]
TOOL = types.FunctionDeclaration(
    name="view_cart", description="See the cart", parameters_json_schema={"type": "object"}
)
USED = {"promptTokenCount": 90, "candidatesTokenCount": 20, "thoughtsTokenCount": 5}


def piece(*parts: dict[str, Any], **more: Any) -> dict[str, Any]:
    return {"candidates": [{"content": {"role": "model", "parts": list(parts)}}], **more}


def streamed(*pieces: dict[str, Any]) -> httpx2.Response:
    body = "".join(f"data: {json.dumps(one)}\r\n\r\n" for one in pieces)
    return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})


def limit_reached(quota: str, retry_delay: str = "39s") -> httpx2.Response:
    """The error Gemini really sent on 25 December 2026, shortened."""
    details = [
        {
            "@type": "type.googleapis.com/google.rpc.QuotaFailure",
            "violations": [{"quotaId": f"GenerateRequests{quota}PerProjectPerModel-FreeTier"}],
        },
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay},
    ]
    error = {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota", "details": details}
    return httpx2.Response(429, json={"error": error})


def broken(code: int) -> httpx2.Response:
    return httpx2.Response(code, json={"error": {"code": code, "status": "X", "message": "no"}})


class Google:
    """Stands in for Google: gives the saved answers in order and keeps what we sent."""

    def __init__(self, *answers: httpx2.Response | Exception) -> None:
        self.answers = iter(answers)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = next(self.answers)
        if isinstance(answer, Exception):
            raise answer
        return answer


async def ask(google: Google, words: list[str] | None = None, waits_its_turn: bool = True) -> Reply:
    async def on_words(text: str) -> None:
        if words is not None:
            words.append(text)

    transport = httpx2.MockTransport(google)
    gemini = GeminiModel("secret-key", "some-model", waits_its_turn, transport)
    return await gemini.ask("Be nice.", HELLO, [TOOL], on_words)


@pytest.mark.anyio
async def test_closing_ends_the_connection_to_google() -> None:
    class Line(httpx2.MockTransport):
        closed = False

        async def aclose(self) -> None:
            self.closed = True

    line = Line(Google(streamed(piece({"text": "hi"}))))
    gemini = GeminiModel("secret-key", "some-model", transport=line)

    async def on_words(text: str) -> None: ...

    await gemini.ask("Be nice.", HELLO, [TOOL], on_words)

    await gemini.close()

    assert line.closed


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[float]]:
    """Note how long we would have waited, without waiting."""
    seconds: list[float] = []

    async def no_wait(delay: float) -> None:
        seconds.append(delay)

    monkeypatch.setattr(model_module, "sleep", no_wait)
    yield seconds


@pytest.mark.anyio
async def test_words_arrive_one_piece_at_a_time_and_then_the_whole_reply() -> None:
    words: list[str] = []
    google = Google(streamed(piece({"text": "Hi "}), piece({"text": "Asha"}, usageMetadata=USED)))

    reply = await ask(google, words)

    assert words == ["Hi ", "Asha"]
    assert reply.message.role == "model"
    assert "".join(part.text or "" for part in reply.message.parts or []) == "Hi Asha"
    assert (reply.input_tokens, reply.output_tokens) == (90, 25)
    assert reply.model == "some-model"


@pytest.mark.anyio
async def test_a_tool_call_keeps_its_hidden_signature() -> None:
    call = {
        "functionCall": {"id": "c1", "name": "view_cart", "args": {}},
        "thoughtSignature": "AP8=",
    }
    words: list[str] = []

    reply = await ask(Google(streamed(piece(call, usageMetadata=USED))), words)

    assert words == []
    assert reply.message.parts is not None
    assert reply.message.parts[0].thought_signature == b"\x00\xff"
    assert [call.name for call in reply.tool_calls] == ["view_cart"]


@pytest.mark.anyio
async def test_the_model_gets_our_instructions_messages_and_tools() -> None:
    google = Google(streamed(piece({"text": "ok"})))

    await ask(google)

    sent = json.loads(google.requests[0].content)
    assert sent["systemInstruction"]["parts"][0]["text"] == "Be nice."
    assert sent["contents"][0]["parts"][0]["text"] == "hello"
    assert sent["tools"][0]["functionDeclarations"][0]["name"] == "view_cart"
    assert "secret-key" not in str(google.requests[0].url)


@pytest.mark.anyio
async def test_too_many_this_minute_waits_and_tries_once_more(waits: list[float]) -> None:
    google = Google(limit_reached("PerMinute"), streamed(piece({"text": "ok"})))

    reply = await ask(google)

    assert reply.message.parts
    assert waits == [39]


@pytest.mark.anyio
async def test_still_too_many_after_waiting_says_so(waits: list[float]) -> None:
    google = Google(limit_reached("PerMinute"), limit_reached("PerMinute"))

    with pytest.raises(ModelUnavailable, match="wait a minute"):
        await ask(google)

    assert len(waits) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("answer", [limit_reached("PerDay"), limit_reached("PerMinute", "3600s")])
async def test_no_waiting_when_it_would_take_too_long(
    answer: httpx2.Response, waits: list[float]
) -> None:
    google = Google(answer)

    with pytest.raises(ModelUnavailable):
        await ask(google)

    assert waits == []
    assert len(google.requests) == 1


@pytest.mark.anyio
async def test_a_model_with_a_backup_says_it_is_busy_at_once(waits: list[float]) -> None:
    google = Google(limit_reached("PerMinute"))
    with pytest.raises(Busy, match=TOO_BUSY):
        await ask(google, waits_its_turn=False)
    assert waits == []
    assert len(google.requests) == 1


@pytest.mark.anyio
async def test_the_daily_limit_says_come_back_tomorrow() -> None:
    with pytest.raises(ModelUnavailable, match="tomorrow"):
        await ask(Google(limit_reached("PerDay")))


@pytest.mark.anyio
@pytest.mark.parametrize("hiccup", [broken(503), httpx2.ConnectError("no line")])
async def test_a_short_hiccup_is_tried_again(hiccup: httpx2.Response | Exception) -> None:
    google = Google(hiccup, streamed(piece({"text": "ok"})))

    assert (await ask(google)).message.parts
    assert len(google.requests) == 2


@pytest.mark.anyio
@pytest.mark.parametrize(
    "make",
    [
        lambda: Google(broken(400)),
        lambda: Google(broken(403)),
        lambda: Google(broken(503), broken(503)),
        lambda: Google(httpx2.ReadTimeout("slow"), httpx2.ReadTimeout("slow")),
        lambda: Google(streamed()),
        lambda: Google(streamed({"candidates": [{"finishReason": "SAFETY"}]})),
        lambda: Google(streamed(piece({"text": ""}))),
    ],
    ids=["bad request", "bad key", "down", "slow", "nothing", "blocked", "empty words"],
)
async def test_other_problems_give_one_plain_message(
    make: Callable[[], Google], caplog: pytest.LogCaptureFixture
) -> None:
    with pytest.raises(ModelUnavailable, match="try again") as problem:
        await ask(make())

    assert "secret-key" not in str(problem.value) + caplog.text


@pytest.mark.anyio
async def test_a_reply_cut_off_at_the_limit_is_not_used() -> None:
    """Half a tool call could order the wrong thing."""
    cut = piece({"text": "I found"})
    cut["candidates"][0]["finishReason"] = "MAX_TOKENS"

    with pytest.raises(ModelUnavailable):
        await ask(Google(streamed(cut)))


@pytest.mark.anyio
@pytest.mark.parametrize(("delay", "waited"), [("60s", [60.0]), ("61s", [])])
async def test_the_longest_wait_is_one_minute(
    delay: str, waited: list[float], waits: list[float]
) -> None:
    google = Google(limit_reached("PerMinute", delay), streamed(piece({"text": "ok"})))

    if waited:
        await ask(google)
    else:
        with pytest.raises(ModelUnavailable, match="wait a minute"):
            await ask(google)

    assert waits == waited


@pytest.mark.anyio
async def test_too_many_without_details_does_not_wait(waits: list[float]) -> None:
    with pytest.raises(ModelUnavailable, match="wait a minute"):
        await ask(Google(broken(429)))

    assert waits == []


@pytest.mark.anyio
async def test_the_models_thoughts_never_reach_the_screen() -> None:
    words: list[str] = []
    google = Google(streamed(piece({"text": "Hmm", "thought": True}, {"text": "Hi"})))

    await ask(google, words)

    assert words == ["Hi"]
