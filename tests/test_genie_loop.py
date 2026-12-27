"""Genie's agent loop, with a fake model and the real tools.

Part 1 tests run_tool, part 2 tests run_turn.
"""

from collections.abc import AsyncGenerator, Sequence
from typing import Any

import pytest
from google.genai import types
from sqlalchemy import Engine

from app.genie.loop import MOST_ROUNDS, STUCK, run_tool, run_turn
from app.genie.model import ModelUnavailable
from app.genie.tools import Tools, open_tools
from tests.fake_model import FakeModel, says, uses
from tests.mcp_client import new_token, saved
from tests.shop import open_market

pytestmark = pytest.mark.anyio


class Screen:
    """What the user's screen was told, in order."""

    def __init__(self) -> None:
        self.events: list[tuple[str, Any]] = []

    async def __call__(self, kind: str, data: Any) -> None:
        self.events.append((kind, data))

    @property
    def words(self) -> str:
        return "".join(data for kind, data in self.events if kind == "words")


@pytest.fixture
async def tools(server: str, migrated_engine: Engine) -> AsyncGenerator[Tools]:
    """The real tools of a vegetarian with a peanut allergy and a budget of 500 rupees."""
    with saved(migrated_engine, open_market):
        async with open_tools(server, new_token(server)) as opened:
            yield opened


def a_call(tool: str, **inputs: Any) -> types.FunctionCall:
    return types.FunctionCall(id="c1", name=tool, args=inputs)


def answers(message: types.Content) -> list[dict[str, Any]]:
    """The tool answers in a message, as the model sees them."""
    found = [part.function_response for part in message.parts or []]
    return [answer.response or {} for answer in found if answer]


def place_with_latest_id(messages: Sequence[types.Content]) -> types.Content:
    """A pushy model: it orders with the newest confirmation id it has seen."""
    ids = [
        answer.get("second_confirmation_id") or answer.get("confirmation_id")
        for message in messages
        for answer in answers(message)
    ]
    return uses("place_order", confirmation_id=[found for found in ids if found][-1])


async def orders_placed(tools: Tools) -> int:
    return 0 if "error" in await tools.use("track_order", {}) else 1


# --- Part 1: run_tool ---


async def test_tool_runs_and_its_answer_goes_back_to_the_model(tools: Tools) -> None:
    call = a_call("add_to_cart", dish_id="DOSA", quantity=2)

    part = await run_tool(call, "two dosas", None, tools, Screen())

    assert part.function_response is not None
    assert (part.function_response.id, part.function_response.name) == ("c1", "add_to_cart")
    assert (part.function_response.response or {})["total_rupees"] == 200


async def test_tool_is_shown_on_the_screen_before_and_after(tools: Tools) -> None:
    screen = Screen()
    call = a_call("add_to_cart", dish_id="DOSA", quantity=2)

    await run_tool(call, "two dosas", None, tools, screen)

    (first, started), (second, finished) = screen.events
    assert (first, second) == ("tool_started", "tool_finished")
    assert started == {"name": "add_to_cart", "inputs": {"dish_id": "DOSA", "quantity": 2}}
    assert finished["name"] == "add_to_cart"
    assert finished["answer"]["total_rupees"] == 200


async def test_tool_shows_the_address_to_the_user_but_not_to_the_model(tools: Tools) -> None:
    await tools.use("add_to_cart", {"dish_id": "DOSA", "quantity": 1})
    address = (await tools.use("preview_order", {}))["delivery_address"]
    screen = Screen()

    part = await run_tool(a_call("preview_order"), "order it", None, tools, screen)

    assert screen.events[-1][1]["answer"]["delivery_address"] == address
    assert address not in part.model_dump_json()


async def test_tool_without_inputs_works(tools: Tools) -> None:
    """The model may leave the inputs out when a tool needs none."""
    call = types.FunctionCall(id="c1", name="view_cart", args=None)

    part = await run_tool(call, "what is in my cart?", None, tools, Screen())

    assert "error" not in part.model_dump_json()


@pytest.mark.parametrize(
    ("message", "is_waiting"), [("yes, but make it two", True), ("yes", False)]
)
async def test_tool_place_order_is_stopped_without_a_real_yes(
    tools: Tools, message: str, is_waiting: bool
) -> None:
    await tools.use("add_to_cart", {"dish_id": "DOSA", "quantity": 1})
    preview = await tools.use("preview_order", {})
    call = a_call("place_order", confirmation_id=preview["confirmation_id"])
    waiting = preview["confirmation_id"] if is_waiting else None

    part = await run_tool(call, message, waiting, tools, Screen())

    assert "Not ordered" in part.model_dump_json()
    assert await orders_placed(tools) == 0


# --- Part 2: run_turn ---


async def test_turn_with_only_words(tools: Tools) -> None:
    screen = Screen()

    turn = await run_turn("hi", [], FakeModel(says("Hello!")), tools, screen)

    assert turn == [types.Content(role="user", parts=[types.Part(text="hi")]), says("Hello!")]
    assert screen.words == "Hello!"


async def test_turn_sends_the_older_chat_first(tools: Tools) -> None:
    model = FakeModel(says("Two it is"))
    history = [types.Content(role="user", parts=[types.Part(text="a dosa")]), says("Added")]

    turn = await run_turn("make it two", history, model, tools, Screen())

    assert model.seen[0][:2] == history
    assert "make it two" in str(model.seen[0][2])
    assert len(turn) == 2, "only this turn is returned, not the older chat"


async def test_turn_runs_a_tool_and_asks_the_model_again(tools: Tools) -> None:
    call = uses("add_to_cart", dish_id="DOSA", quantity=1)
    model = FakeModel(call, says("Added a dosa"))

    turn = await run_turn("a dosa", [], model, tools, Screen())

    assert [message.role for message in turn] == ["user", "model", "user", "model"]
    assert model.seen[1] == turn[:3], "the model sees its own call and the answer"
    assert answers(turn[2])[0]["total_rupees"] == 100


async def test_turn_answers_two_calls_together_and_in_order(tools: Tools) -> None:
    both = types.Content(
        role="model",
        parts=[
            *(uses("add_to_cart", dish_id="DOSA", quantity=1).parts or []),
            *(uses("add_to_cart", dish_id="IDLI", quantity=1).parts or []),
        ],
    )

    turn = await run_turn("a dosa and an idli", [], FakeModel(both, says("Done")), tools, Screen())

    assert len(turn) == 4
    assert [answer["total_rupees"] for answer in answers(turn[2])] == [100, 160]


async def test_turn_goes_on_after_a_refusal(tools: Tools) -> None:
    model = FakeModel(
        uses("add_to_cart", dish_id="SATAY", quantity=1),
        says("That has peanuts, which you're allergic to."),
    )
    screen = Screen()

    turn = await run_turn("one satay", [], model, tools, screen)

    assert "peanut" in answers(turn[2])[0]["error"]
    assert "allergic" in screen.words


async def test_turn_orders_only_after_the_user_says_yes(tools: Tools) -> None:
    asks = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        says("Shall I place this order?"),
    )
    first = await run_turn("order a dosa", [], asks, tools, Screen())
    assert await orders_placed(tools) == 0

    places = FakeModel(place_with_latest_id, says("Ordered!"))
    second = await run_turn("yes", first, places, tools, Screen())

    assert answers(second[2])[0]["order_placed"] is True
    assert await orders_placed(tools) == 1


async def test_turn_cannot_preview_and_order_in_one_go(tools: Tools) -> None:
    pushy = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        place_with_latest_id,
        says("Shall I place this order?"),
    )

    turn = await run_turn("yes", [], pushy, tools, Screen())

    assert "hasn't answered" in answers(turn[6])[0]["error"]
    assert await orders_placed(tools) == 0


async def test_turn_with_a_big_order_needs_a_second_yes(tools: Tools) -> None:
    await tools.use("add_to_cart", {"dish_id": "FEAST", "quantity": 3})
    first = await run_turn(
        "order it", [], FakeModel(uses("preview_order"), says("Shall I?")), tools, Screen()
    )

    pushy = FakeModel(place_with_latest_id, place_with_latest_id, says("It's ₹3,000. Sure?"))
    second = await run_turn("yes", first, pushy, tools, Screen())
    assert await orders_placed(tools) == 0

    places = FakeModel(place_with_latest_id, says("Ordered!"))
    await run_turn("yes", [*first, *second], places, tools, Screen())
    assert await orders_placed(tools) == 1


async def test_turn_never_goes_on_forever(tools: Tools) -> None:
    confused = FakeModel(*[uses("view_cart")] * (MOST_ROUNDS + 5))
    screen = Screen()

    turn = await run_turn("hi", [], confused, tools, screen)

    assert len(confused.seen) == MOST_ROUNDS
    assert screen.words == STUCK
    assert turn[-1] == says(STUCK), "the saved chat must end with Genie's words"


async def test_turn_that_the_model_cannot_finish_is_still_remembered(tools: Tools) -> None:
    """The cart has changed. If Genie forgot that, "make it two" would mean nothing."""
    fails = FakeModel(uses("add_to_cart", dish_id="DOSA", quantity=1), ModelUnavailable("Busy."))
    screen = Screen()

    turn = await run_turn("a dosa", [], fails, tools, screen)

    assert screen.events[-1] == ("error", "Busy.")
    assert [message.role for message in turn] == ["user", "model", "user", "model"]
    assert answers(turn[2])[0]["total_rupees"] == 100
    assert turn[-1] == says("Busy."), "the saved chat must end with Genie's words"


async def test_turn_that_failed_still_cancels_an_older_preview(tools: Tools) -> None:
    await tools.use("add_to_cart", {"dish_id": "DOSA", "quantity": 1})
    asks = FakeModel(uses("preview_order"), says("Shall I place this order?"))
    first = await run_turn("order it", [], asks, tools, Screen())
    second = await run_turn("no, wait", first, FakeModel(ModelUnavailable("")), tools, Screen())

    pushy = FakeModel(place_with_latest_id, says("Shall I place it now?"))
    await run_turn("ok thanks", [*first, *second], pushy, tools, Screen())

    assert await orders_placed(tools) == 0


async def test_turn_may_answer_in_its_very_last_round(tools: Tools) -> None:
    model = FakeModel(*[uses("view_cart")] * (MOST_ROUNDS - 1), says("Empty."))
    screen = Screen()

    turn = await run_turn("hi", [], model, tools, screen)

    assert turn[-1] == says("Empty.")
    assert screen.words == "Empty."


async def test_turn_does_not_order_a_cart_changed_after_the_preview(tools: Tools) -> None:
    changed = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        uses("add_to_cart", dish_id="DOSA", quantity=2),
        says("Now two. Shall I?"),
    )
    first = await run_turn("a dosa, no, two", [], changed, tools, Screen())

    places = FakeModel(place_with_latest_id, says("Let me preview again."))
    second = await run_turn("yes", first, places, tools, Screen())

    assert "error" in answers(second[2])[0]
    assert await orders_placed(tools) == 0


async def test_turn_does_not_order_without_a_confirmation_id(tools: Tools) -> None:
    await tools.use("add_to_cart", {"dish_id": "DOSA", "quantity": 1})

    turn = await run_turn(
        "yes", [], FakeModel(uses("place_order"), says("Sorry.")), tools, Screen()
    )

    assert "Not ordered" in answers(turn[2])[0]["error"]
    assert await orders_placed(tools) == 0
