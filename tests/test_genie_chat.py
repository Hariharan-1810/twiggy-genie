"""The chat, from the user's message to the live answer. Only the model is fake."""

import json
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from threading import Event
from time import monotonic, sleep
from typing import Any
from unittest.mock import ANY

import anyio
import httpx2
import pytest
from google.genai import types
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from app.config import get_settings
from app.genie.api import the_model
from app.genie.backup import BOTH_USED_UP, ModelWithBackup
from app.genie.chat import ASK_AGAIN, BUSY, MOVED_ON
from app.genie.model import (
    DONE_FOR_TODAY,
    TRY_AGAIN,
    Model,
    ModelUnavailable,
    Reply,
    SendWords,
    UsedUp,
)
from app.main import app
from app.models import ModelCall, Order, OrderItem
from app.rate_limit import limiter
from tests.fake_model import FakeModel, says, uses
from tests.mcp_client import new_token, saved
from tests.shop import open_market
from tests.test_accounts import SIGN_UP
from tests.test_genie_loop import place_with_latest_id

DONE: tuple[str, Any] = ("done", ANY)


@pytest.fixture
def asha(server: str, migrated_engine: Engine) -> Iterator[httpx2.Client]:
    """A logged-in vegetarian with a peanut allergy, on the chat page."""
    with saved(migrated_engine, open_market), log_in(server) as browser:
        yield browser


@pytest.fixture
def genie_is() -> Iterator[Callable[[Model], None]]:
    """Put a fake model behind Genie."""

    def use(model: Model) -> None:
        app.dependency_overrides[the_model] = lambda: model

    yield use
    app.dependency_overrides.clear()


def log_in(server: str, **changes: Any) -> httpx2.Client:
    reply = httpx2.post(f"{server}/api/signup", json=SIGN_UP | changes)
    # By hand, because the login cookie is never sent over plain http.
    cookie = f"genie_session={reply.cookies['genie_session']}"
    return httpx2.Client(base_url=server, headers={"Cookie": cookie}, timeout=20)


def events(lines: Iterable[str]) -> Iterator[tuple[str, Any]]:
    kind = ""
    for line in lines:
        if line.startswith("event: "):
            kind = line.removeprefix("event: ")
        elif line.startswith("data: "):
            yield kind, json.loads(line.removeprefix("data: "))


def latest_turn(browser: httpx2.Client) -> int:
    return int(browser.get("/api/chat").json()["latest_turn"])


def chat(
    browser: httpx2.Client, message: str, seen_turn: int | None = None
) -> list[tuple[str, Any]]:
    """Send a message and read everything that happens until Genie is done.

    Like a page that is up to date, unless seen_turn says what an older page still shows.
    """
    seen = latest_turn(browser) if seen_turn is None else seen_turn
    body = {"message": message, "latest_turn": seen}
    with browser.stream("POST", "/api/chat", json=body) as reply:
        assert reply.status_code == 200
        assert reply.headers["content-type"].startswith("text/event-stream")
        return list(events(reply.iter_lines()))


def past_chat(browser: httpx2.Client) -> list[tuple[str, str]]:
    return [(said["kind"], said["text"]) for said in browser.get("/api/chat").json()["lines"]]


def count(engine: Engine, table: type[Order] | type[ModelCall]) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(table)) or 0


class SlowModel(FakeModel):
    """Thinks until the test says go on."""

    def __init__(self, *replies: types.Content) -> None:
        super().__init__(*replies)
        self.thinking, self.go_on = Event(), Event()

    async def ask(
        self,
        instructions: str,
        messages: Sequence[types.Content],
        tools: Sequence[types.FunctionDeclaration],
        on_words: SendWords,
    ) -> Reply:
        self.thinking.set()
        with anyio.fail_after(10):
            while not self.go_on.is_set():
                await anyio.sleep(0.01)
        return await super().ask(instructions, messages, tools, on_words)


# --- Talking ---


def test_the_answer_arrives_as_events(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    genie_is(FakeModel(uses("view_cart"), says("Your cart is empty.")))

    started, finished, words, done = chat(asha, "what is in my cart?")

    assert started == ("tool_started", {"name": "view_cart", "inputs": {}})
    assert finished[0] == "tool_finished"
    assert (words, done) == (("words", "Your cart is empty."), DONE)


def test_an_order_over_several_messages(
    asha: httpx2.Client, genie_is: Callable[[Model], None], migrated_engine: Engine
) -> None:
    model = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        says("Shall I place this order?"),
        place_with_latest_id,
        says("Ordered!"),
    )
    genie_is(model)

    first = chat(asha, "order a dosa")
    assert count(migrated_engine, Order) == 0
    second = chat(asha, "yes")

    assert count(migrated_engine, Order) == 1
    assert second[1][1]["answer"]["order_placed"] is True
    # The address is for the user's screen. The model must never get it.
    assert first[3][1]["answer"]["delivery_address"] == "12 MG Road"
    assert "12 MG Road" not in str(model.seen)


def test_saying_yes_again_after_a_failure_does_not_order_twice(
    asha: httpx2.Client, genie_is: Callable[[Model], None], migrated_engine: Engine
) -> None:
    """The order went through, but the model failed before it could say so."""
    model = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        says("Shall I place this order?"),
        place_with_latest_id,
        ModelUnavailable(TRY_AGAIN),
        place_with_latest_id,
        says("It was already ordered."),
    )
    genie_is(model)
    chat(asha, "order a dosa")
    assert ("error", TRY_AGAIN) in chat(asha, "yes")

    again = chat(asha, "yes")

    assert "Not ordered" in again[1][1]["answer"]["error"]
    assert count(migrated_engine, Order) == 1
    assert "The order is placed." in str(model.seen[5]), "Genie knows it already ordered"


# --- Two phones, one account ---


def test_a_yes_to_an_old_screen_orders_nothing(
    asha: httpx2.Client, genie_is: Callable[[Model], None], migrated_engine: Engine
) -> None:
    """One phone still shows 1 dosa, while the other one has already made it 4."""
    model = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        says("1 dosa. Shall I place this order?"),
        uses("add_to_cart", dish_id="DOSA", quantity=4),
        uses("preview_order"),
        says("4 dosas. Shall I place this order?"),
        place_with_latest_id,
        says("Ordered!"),
    )
    genie_is(model)
    first_phone_shows = chat(asha, "order a dosa")[-1][1]["latest_turn"]
    chat(asha, "make it four")

    assert chat(asha, "yes", first_phone_shows) == [("moved_on", MOVED_ON), DONE]
    assert count(migrated_engine, Order) == 0
    assert past_chat(asha)[-1] == ("genie", "4 dosas. Shall I place this order?")

    chat(asha, "yes")  # after looking at the newer one
    with Session(migrated_engine) as session:
        assert session.scalars(select(OrderItem.quantity)).all() == [4]


def test_a_yes_over_genies_voice_gets_one_short_question(
    asha: httpx2.Client, genie_is: Callable[[Model], None], migrated_engine: Engine
) -> None:
    """A friend had to say yes four times: each one led to a new preview, read aloud again."""
    model = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        says("1 dosa for 100 rupees. Shall I place this order?"),
        place_with_latest_id,
        says("Order placed!"),
    )
    genie_is(model)
    turn = chat(asha, "order a dosa")[-1][1]["latest_turn"]

    for _ in range(2):  # it may happen again
        again = chat(asha, "… yeah go ahead and place this order", turn)
        assert again == [
            ("words", ASK_AGAIN),
            ("done", {"latest_turn": turn, "asks_again": True}),
        ]
    assert count(migrated_engine, Order) == 0
    assert len(model.seen) == 3, "the model isn't asked"

    chat(asha, "yes", turn)
    assert count(migrated_engine, Order) == 1


def test_a_yes_over_genies_voice_without_a_preview_goes_to_genie(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    genie_is(FakeModel(says("Do you like dosa?"), says("Great, plain or masala?")))
    chat(asha, "hi")
    assert chat(asha, "… yes")[0] == ("words", "Great, plain or masala?")


def test_a_page_learns_the_number_of_every_turn(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    genie_is(FakeModel(says("Hello!"), ModelUnavailable(TRY_AGAIN), says("Bye!")))
    assert latest_turn(asha) == 0

    seen = 0
    for message in ("hi", "a dosa", "bye"):  # the second one fails, and is saved too
        done = chat(asha, message, seen)[-1]
        assert done == ("done", {"latest_turn": latest_turn(asha)})
        seen = done[1]["latest_turn"]
    assert len(past_chat(asha)) == 6


def test_a_page_that_does_not_say_what_it_shows_is_stopped_too(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    model = FakeModel(says("Hello!"))
    genie_is(model)
    chat(asha, "hi")

    assert "moved_on" in asha.post("/api/chat", json={"message": "yes"}).text
    assert len(model.seen) == 1, "the model isn't even asked"


def test_a_new_chat_on_one_phone_stops_the_other(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    genie_is(FakeModel(says("Hello!"), says("Hello again!")))
    other_phone_shows = chat(asha, "hi")[-1][1]["latest_turn"]
    asha.delete("/api/chat")

    assert chat(asha, "yes", other_phone_shows)[0][0] == "moved_on"
    assert chat(asha, "hi")[0] == ("words", "Hello again!")


# --- The saved chat ---


def test_the_page_can_show_the_chat_again(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    genie_is(FakeModel(uses("view_cart"), says("It's empty."), says("Bye!")))
    assert past_chat(asha) == []

    chat(asha, "my cart?")
    chat(asha, "bye")

    assert past_chat(asha) == [
        ("user", "my cart?"),
        ("tool", "view_cart"),
        ("genie", "It's empty."),
        ("user", "bye"),
        ("genie", "Bye!"),
    ]


def test_a_new_chat_forgets_the_old_one(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    model = FakeModel(says("Hello!"), says("Hello again!"))
    genie_is(model)
    chat(asha, "I love dosas")

    assert asha.delete("/api/chat").status_code == 204

    assert past_chat(asha) == []
    chat(asha, "hi")
    assert "dosas" not in str(model.seen[1])


def test_nobody_sees_the_chat_of_someone_else(
    server: str, asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    model = FakeModel(says("Hello!"), says("Hello!"))
    genie_is(model)
    chat(asha, "my secret")

    with log_in(server, email="ravi@example.com") as ravi:
        assert past_chat(ravi) == []
        chat(ravi, "hi")
        ravi.delete("/api/chat")

    assert "my secret" not in str(model.seen[1])
    assert past_chat(asha) == [("user", "my secret"), ("genie", "Hello!")]


# --- Who and what is let in ---


def test_only_the_logged_in_user_can_chat(server: str, asha: httpx2.Client) -> None:
    ai = {"Authorization": f"Bearer {new_token(server)}"}

    for method in ("GET", "POST", "DELETE"):
        body = {"message": "hi"}
        nobody = httpx2.request(method, f"{server}/api/chat", json=body)
        an_ai = httpx2.request(method, f"{server}/api/chat", json=body, headers=ai)
        assert (nobody.status_code, an_ai.status_code) == (401, 403), method


@pytest.mark.parametrize("message", ["", "  \n ", "a" * 1001, "hi\x00", None])
def test_a_bad_message_is_refused(
    asha: httpx2.Client, genie_is: Callable[[Model], None], message: str | None
) -> None:
    genie_is(FakeModel())
    assert asha.post("/api/chat", json={"message": message}).status_code == 422


def test_a_message_may_have_several_lines(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    genie_is(FakeModel(says("Sure")))
    chat(asha, "a dosa\nand an idli\n")
    assert past_chat(asha)[0] == ("user", "a dosa and an idli")


def test_without_a_key_for_the_model_the_chat_says_so(asha: httpx2.Client) -> None:
    reply = asha.post("/api/chat", json={"message": "hi"})
    assert reply.status_code == 503
    assert "Genie" in reply.json()["detail"]


# --- Limits and failures ---


def test_a_failed_question_to_the_model_counts_too(
    asha: httpx2.Client,
    genie_is: Callable[[Model], None],
    migrated_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Google counts it. Otherwise asking for endless stories would use up everyone's day."""
    monkeypatch.setattr(get_settings(), "genie_calls_per_user_per_day", 1)
    genie_is(FakeModel(ModelUnavailable(TRY_AGAIN), says("never said")))
    chat(asha, "a very long story")

    assert "for today" in chat(asha, "again")[0][1]
    assert count(migrated_engine, ModelCall) == 1


def test_every_question_to_the_model_counts(
    asha: httpx2.Client,
    genie_is: Callable[[Model], None],
    migrated_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "genie_calls_per_user_per_day", 2)
    model = FakeModel(uses("view_cart"), uses("view_cart"), says("never said"))
    genie_is(model)

    *_, (kind, why), done = chat(asha, "hi")

    assert (kind, done) == ("error", DONE)
    assert "for today" in why
    assert len(model.seen) == 2, "the limit holds in the middle of a turn too"
    assert count(migrated_engine, ModelCall) == 2


@pytest.mark.parametrize(
    ("problem", "shown"),
    [(ModelUnavailable("Come back later."), "Come back later."), (RuntimeError("x"), TRY_AGAIN)],
)
def test_a_failure_is_explained_and_the_chat_goes_on(
    asha: httpx2.Client, genie_is: Callable[[Model], None], problem: Exception, shown: str
) -> None:
    genie_is(FakeModel(problem, says("Hello!")))

    assert chat(asha, "hi") == [("error", shown), DONE]

    assert past_chat(asha) == [("user", "hi"), ("genie", shown)]
    assert chat(asha, "hi") == [("words", "Hello!"), DONE]


def test_a_message_is_remembered_even_if_the_tools_break(
    asha: httpx2.Client, genie_is: Callable[[Model], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Forgetting a "no, wait" would leave the older preview open for a later "ok"."""

    def broken(address: str, key: str) -> None:
        raise OSError("no connection")

    genie_is(FakeModel(says("never said")))
    monkeypatch.setattr("app.genie.chat.open_tools", broken)

    assert chat(asha, "no, wait") == [("error", TRY_AGAIN), DONE]
    assert past_chat(asha) == [("user", "no, wait"), ("genie", TRY_AGAIN)]


def test_the_page_is_told_when_the_backup_model_answered(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    main = FakeModel(says("Hello!"), UsedUp(DONE_FOR_TODAY))
    genie_is(ModelWithBackup(main, FakeModel(says("Hi from me"), UsedUp(DONE_FOR_TODAY))))

    assert "backup_model" not in chat(asha, "hi")[-1][1]
    assert chat(asha, "hi")[-1][1]["backup_model"] == "fake"
    assert chat(asha, "hi")[0] == ("error", BOTH_USED_UP)


def test_one_message_at_a_time(asha: httpx2.Client, genie_is: Callable[[Model], None]) -> None:
    model = SlowModel(says("Hello!"))
    genie_is(model)

    with asha.stream("POST", "/api/chat", json={"message": "hi"}) as first:
        assert model.thinking.wait(10)
        assert chat(asha, "hi again") == [("error", BUSY), DONE]
        # Or the answer would come back into the new chat when it is saved.
        assert asha.delete("/api/chat").status_code == 409
        model.go_on.set()
        assert list(events(first.iter_lines())) == [("words", "Hello!"), DONE]


def test_closing_the_page_does_not_stop_genie_halfway(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    model = SlowModel(uses("add_to_cart", dish_id="DOSA", quantity=1), says("Added."))
    genie_is(model)

    with asha.stream("POST", "/api/chat", json={"message": "a dosa"}):
        assert model.thinking.wait(10)
    model.go_on.set()

    give_up = monotonic() + 10
    while not past_chat(asha) and monotonic() < give_up:
        sleep(0.05)
    assert past_chat(asha)[-1] == ("genie", "Added.")


def test_no_database_connection_is_held_while_the_model_thinks(
    asha: httpx2.Client, genie_is: Callable[[Model], None], migrated_engine: Engine
) -> None:
    """There are only 15, and an answer can take a minute."""
    model = SlowModel(says("Hello!"))
    genie_is(model)

    with asha.stream("POST", "/api/chat", json={"message": "hi"}) as reply:
        assert model.thinking.wait(10)
        assert isinstance(migrated_engine.pool, QueuePool)
        in_use = migrated_engine.pool.checkedout()
        model.go_on.set()
        list(reply.iter_lines())

    assert in_use == 0


# --- Edges of the chat's web addresses ---


@pytest.mark.parametrize("body", [{}, {"message": 5}, {"message": ["yes"]}, {"text": "hi"}])
def test_a_message_that_is_not_text_is_refused(
    asha: httpx2.Client, genie_is: Callable[[Model], None], body: dict[str, Any]
) -> None:
    genie_is(FakeModel())
    assert asha.post("/api/chat", json=body).status_code == 422


@pytest.mark.parametrize("message", ["a" * 1000, "मुझे मीठा चाहिए 🍮", "'; drop table users; --"])
def test_any_real_text_is_kept_as_it_is(
    asha: httpx2.Client, genie_is: Callable[[Model], None], message: str
) -> None:
    genie_is(FakeModel(says(message)))
    assert chat(asha, message)[0] == ("words", message)
    assert past_chat(asha) == [("user", message), ("genie", message)]


def test_the_answer_is_written_the_way_the_page_reads_it(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    """web/src/events.ts needs one `event:` line then one `data:` line, then an empty line."""
    words = "two\nlines\r\nand\u2028more"
    genie_is(FakeModel(uses("view_cart"), says(words)))

    raw = asha.post("/api/chat", json={"message": "hi"}).text

    assert raw.endswith("\n\n")
    blocks = [block for block in raw.split("\n\n") if block and not block.startswith(":")]
    assert len(blocks) == 4
    for block in blocks:
        assert re.fullmatch("event: [a-z_]+\ndata: [^\r\n\u2028\u2029]+", block), block
    assert ("words", words) in events(raw.split("\n"))


def test_too_many_messages_in_a_minute_are_refused(
    asha: httpx2.Client,
    genie_is: Callable[[Model], None],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(limiter, "_clock", lambda: 0.0)  # so a new minute can't start halfway
    model = FakeModel(*[says("ok")] * 21)
    genie_is(model)
    for _ in range(20):
        chat(asha, "hi")

    assert asha.post("/api/chat", json={"message": "hi"}).status_code == 429
    assert len(model.seen) == 20


def test_the_latest_order_is_the_newest_one(asha: httpx2.Client) -> None:
    def order(dish: str) -> str:
        asha.post("/api/cart", json={"dish_id": dish}).raise_for_status()
        preview = asha.post("/api/orders/preview").json()
        placed = asha.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
        return str(placed.json()["order"]["order_id"])

    order("DOSA")
    newest = order("IDLI")

    assert asha.get("/api/orders/latest").json()["order_id"] == newest
    asha.post(f"/api/orders/{newest}/cancel").raise_for_status()
    latest = asha.get("/api/orders/latest").json()
    assert (latest["order_id"], latest["status"]) == (newest, "CANCELLED")


def test_the_latest_order_needs_a_login(server: str) -> None:
    assert httpx2.get(f"{server}/api/orders/latest").status_code == 401


def test_genie_knows_the_users_usual_from_their_past_orders(
    asha: httpx2.Client, genie_is: Callable[[Model], None]
) -> None:
    genie = FakeModel(says("What do you like?"), says("Your usual, the Dosa?"))
    genie_is(genie)
    chat(asha, "my usual please")

    asha.post("/api/cart", json={"dish_id": "DOSA"})
    preview = asha.post("/api/orders/preview").json()
    asha.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
    chat(asha, "my usual please")

    before, after = genie.told
    assert "no past orders" in before
    assert "Dosa from Chaat Hub" in after
