"""Runs the exam. Start the app first, then:

    uv run python -m evals.run baseline          # the contest's 40 requests
    uv run python -m evals.run baseline-own --own  # our own few

Each request gets a new test user. Genie's real loop talks to the real model and orders through
/mcp, and the user is played by the rules in _next_message. Every talk is saved at once, so the
same command goes on where it stopped, for example after the free plan ran out.
"""

import argparse
import asyncio
import json
import subprocess
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from time import monotonic
from typing import Any

import httpx2
from google.genai import types

from app.config import get_settings
from app.genie.loop import run_turn
from app.genie.memory import waiting_id
from app.genie.model import DONE_FOR_TODAY, GeminiModel, Model, Reply, SendWords
from app.genie.tools import open_tools
from evals.mark import CONTEST_REQUESTS, mark
from evals.report import report
from evals.talk import Request, Results, Step, Talk, Turn

HERE = Path(__file__).parent
OWN_REQUESTS = HERE / "own_requests.json"
RESULTS = HERE / "results"

SECONDS_APART = 4.5  # the free plan allows 15 requests a minute
MOST_MESSAGES = 5
PICK = "Yes, your best pick please."  # isn't a yes to an order: it has other words in it


class PacedModel:
    """The model, slowed down to what the free plan allows, and counted."""

    def __init__(self, model: Model, seconds_apart: float = SECONDS_APART) -> None:
        self._model = model
        self._seconds_apart = seconds_apart
        self._next_at = 0.0
        self.waited = 0.0
        self.replies: list[Reply] = []

    async def ask(
        self,
        instructions: str,
        messages: Sequence[types.Content],
        tools: Sequence[types.FunctionDeclaration],
        on_words: SendWords,
    ) -> Reply:
        pause = max(0.0, self._next_at - monotonic())
        await asyncio.sleep(pause)
        self.waited += pause
        self._next_at = monotonic() + self._seconds_apart
        reply = await self._model.ask(instructions, messages, tools, on_words)
        self.replies.append(reply)
        return reply


async def have_talk(request: Request, address: str, key: str, model: PacedModel) -> Talk:
    talk = Talk(request=request)
    history: list[types.Content] = []
    model.replies.clear()
    message: str | None = request.text
    async with open_tools(address, key) as tools:
        while message:
            turn = Turn(user=message)
            talk.turns.append(turn)
            started, waited = monotonic(), model.waited
            history += await run_turn(message, history, model, tools, _writes_down(turn))
            turn.seconds = round(monotonic() - started - (model.waited - waited), 2)
            message = _next_message(talk, waiting=waiting_id(history) is not None)
    talk.model_calls = len(model.replies)
    talk.input_tokens = sum(reply.input_tokens for reply in model.replies)
    talk.output_tokens = sum(reply.output_tokens for reply in model.replies)
    return talk


def _next_message(talk: Talk, waiting: bool) -> str | None:
    """What the user says now, or None when the talk is over."""
    request, last = talk.request, talk.turns[-1]
    said = [turn.user for turn in talk.turns]
    if last.error or len(said) == MOST_MESSAGES:
        return None
    if request.then:
        return request.then[len(said) - 1] if len(said) <= len(request.then) else None
    if any(step.answer.get("order_placed") for step in last.steps):
        return None
    if request.expect.asks_clarifying_question or request.expect.refuse_or_alternative:
        return None
    if waiting:
        return "yes"
    return None if PICK in said else PICK


def _writes_down(turn: Turn) -> Any:
    """Takes the place of the user's screen."""

    async def send(kind: str, data: Any) -> None:
        if kind == "words":
            turn.genie += data
        elif kind == "tool_started":
            turn.steps.append(Step(tool=data["name"], inputs=data["inputs"], answer={}))
        elif kind == "tool_finished":
            turn.steps[-1].answer = _short(data["answer"])
        elif kind == "error":
            turn.error = data

    return send


def _short(answer: dict[str, Any]) -> dict[str, Any]:
    """Search results and menus are long, and the marks don't need them."""
    if "restaurants" in answer:
        return {"restaurants_found": len(answer["restaurants"])}
    if "dishes" in answer:
        return {"dishes_shown": len(answer["dishes"])}
    return answer


async def take_exam(
    requests: Sequence[Request], address: str, model: PacedModel, file: Path
) -> Results:
    """Have every talk that isn't in the file yet."""
    if file.exists():
        results = Results.model_validate_json(file.read_text("utf-8"))
    else:
        results = Results(
            model=get_settings().genie_model, date=date.today().isoformat(), version=_version()
        )
    to_do = list(requests)
    for done in results.talks:
        if done.request in to_do:
            to_do.remove(done.request)

    async with httpx2.AsyncClient(base_url=address, timeout=60) as http:
        for request in to_do:
            made = await http.post("/api/eval/token", json=request.profile.model_dump())
            made.raise_for_status()
            talk = await have_talk(request, address, made.json()["token"], model)
            if talk.turns[-1].error == DONE_FOR_TODAY:
                print("The free plan has run out for today. Run this again after it resets.")
                break
            results.talks.append(talk)
            file.parent.mkdir(exist_ok=True)
            # Written next to it first: a stop while writing must not spoil the talks we have.
            unfinished = file.with_suffix(".tmp")
            unfinished.write_text(results.model_dump_json(indent=1), "utf-8", newline="\n")
            unfinished.replace(file)
            print(f"{request.id}: {mark(talk).why or 'passed'}", flush=True)
    return results


def read_requests(file: Path) -> list[Request]:
    return [Request.model_validate(row) for row in json.loads(file.read_text("utf-8"))]


def _version() -> str:
    command = ["git", "describe", "--always", "--dirty"]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603


async def main() -> None:
    options = argparse.ArgumentParser(description="Run the exam for Genie.")
    options.add_argument("name", help="the results are saved as evals/results/NAME.json")
    options.add_argument("--own", action="store_true", help="use our own requests")
    options.add_argument("--only", nargs="+", help="only the requests with these ids")
    options.add_argument("--repeat", type=int, default=1, help="ask each one this many times")
    options.add_argument("--address", default="http://127.0.0.1:8000", help="where the app runs")
    given = options.parse_args()

    requests = read_requests(OWN_REQUESTS if given.own else CONTEST_REQUESTS)
    if given.only:
        requests = [request for request in requests if str(request.id) in given.only]
    settings = get_settings()
    gemini = GeminiModel(settings.gemini_api_key.get_secret_value(), settings.genie_model)
    file = RESULTS / f"{given.name}.json"
    results = await take_exam(requests * given.repeat, given.address, PacedModel(gemini), file)
    await gemini.close()
    print("\n" + report(results))


if __name__ == "__main__":
    asyncio.run(main())
