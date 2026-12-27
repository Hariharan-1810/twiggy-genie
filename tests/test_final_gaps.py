"""Sentences of the brief, and newer features, that had no direct proof."""

from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.genie import usage
from app.genie.model import Model
from app.main import app
from app.models import Order, OrderItem, Profile
from app.orders import track_order
from tests.fake_model import FakeModel, says, uses
from tests.mcp_client import saved
from tests.shop import make_person, open_market
from tests.test_genie_chat import asha, chat, genie_is, past_chat  # noqa: F401
from tests.test_genie_loop import place_with_latest_id
from tests.test_genie_usage import REPLY
from tests.test_orders import Clock, clock, order_now, person  # noqa: F401


def test_status_says_genie_is_down_when_todays_answers_are_used_up(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_market(db)
    monkeypatch.setattr(get_settings(), "genie_calls_per_day", 1)
    usage.record(db, make_person(db).user_id, REPLY)
    # By hand: monkeypatch would delete the model afterwards, and the shared server needs it.
    model_before = getattr(app.state, "genie_model", None)
    app.state.genie_model = object()
    app.dependency_overrides[get_session] = lambda: db
    try:
        status = TestClient(app).get("/api/status").json()
    finally:
        app.dependency_overrides.clear()
        app.state.genie_model = model_before

    assert (status["database"], status["genie"], status["genie_answers_left"]) == (True, False, 0)


def test_the_cart_buttons_keep_the_cart_rules_over_the_web(db: Session) -> None:
    """The dish cards and menus change the cart here, without any AI."""
    open_market(db)
    app.dependency_overrides[get_session] = lambda: db
    client = TestClient(app, base_url="https://testserver")
    try:
        guest = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
        client.post("/api/guest", json=guest)
        client.post("/api/cart", json={"dish_id": "DOSA", "quantity": 2})

        other = client.post("/api/cart", json={"dish_id": "PIZZA"})
        assert other.status_code == 409
        assert client.get("/api/cart").json()["total_rupees"] == 200

        unsafe = client.post("/api/cart", json={"dish_id": "SATAY", "replace_cart": True})
        assert unsafe.status_code == 409
        assert client.get("/api/cart").json()["total_rupees"] == 200, "a refusal empties nothing"

        for quantity in (-1, 51):
            body = {"dish_id": "DOSA", "quantity": quantity}
            assert client.post("/api/cart", json=body).status_code == 409

        swapped = client.post("/api/cart", json={"dish_id": "PIZZA", "replace_cart": True}).json()
        assert [item["dish_id"] for item in swapped["items"]] == ["PIZZA"]

        emptied = client.post("/api/cart", json={"dish_id": "PIZZA", "quantity": 0}).json()
        assert (emptied["items"], emptied["restaurant_id"]) == ([], None)
    finally:
        app.dependency_overrides.clear()


def test_a_faster_simulator_delivers_sooner(
    db: Session,
    person: Profile,  # noqa: F811
    clock: Clock,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order = order_now(db, person)
    clock.forward(minutes=1)
    assert track_order(db, person, str(order.order_id)).status == "PREPARING"

    monkeypatch.setattr(get_settings(), "order_speed", 100)

    faster = track_order(db, person, str(order.order_id))
    assert (faster.status, faster.minutes_left, faster.can_cancel) == ("DELIVERED", 0, False)


def test_a_guest_can_order_with_genie_and_see_the_chat_again(
    server: str,
    migrated_engine: Engine,
    genie_is: Callable[[Model], None],  # noqa: F811
) -> None:
    genie_is(FakeModel(uses("add_to_cart", dish_id="DOSA", quantity=1), says("Added.")))
    with saved(migrated_engine, open_market):
        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
        reply = httpx2.post(f"{server}/api/guest", json=profile)
        cookie = f"genie_session={reply.cookies['genie_session']}"
        with httpx2.Client(base_url=server, headers={"Cookie": cookie}, timeout=20) as guest:
            chat(guest, "add a dosa")

            assert past_chat(guest) == [
                ("user", "add a dosa"),
                ("tool", "add_to_cart"),
                ("genie", "Added."),
            ]
            assert guest.get("/api/cart").json()["total_rupees"] == 100


def test_swapping_a_dish_in_a_later_message_orders_only_the_new_one(
    asha: httpx2.Client,  # noqa: F811
    genie_is: Callable[[Model], None],  # noqa: F811
    migrated_engine: Engine,
) -> None:
    model = FakeModel(
        uses("add_to_cart", dish_id="DOSA", quantity=1),
        uses("preview_order"),
        says("Shall I place this order?"),
        uses("add_to_cart", dish_id="IDLI", quantity=1),
        uses("add_to_cart", dish_id="DOSA", quantity=0),
        uses("preview_order"),
        says("Swapped. Shall I place this order?"),
        place_with_latest_id,
        says("Ordered!"),
    )
    genie_is(model)

    chat(asha, "order a dosa")
    chat(asha, "swap the dosa for something else")
    assert "DOSA" in str(model.seen[3]), "the model still knows which dish to take out"
    chat(asha, "yes")

    with Session(migrated_engine) as session:
        assert session.scalars(select(OrderItem.dish_id)).all() == ["IDLI"]
        assert session.scalars(select(Order.total_rupees)).all() == [60]
