"""No order without a fresh, matching confirmation. No exceptions."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, event, func, select
from sqlalchemy.orm import Session

from app import orders
from app.cart import add_to_cart, view_cart
from app.db import get_session
from app.errors import NotFound, Refused
from app.main import app
from app.models import CartItem, Dish, Order, Profile, Restaurant, User
from app.orders import cancel_order, list_orders, place_order, preview_order, track_order
from tests.shop import make_person, open_market

START = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


class Clock:
    now = START

    def forward(self, **time: float) -> None:
        self.now += timedelta(**time)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(orders, "_now", lambda: clock.now)
    return clock


@pytest.fixture
def person(db: Session, clock: Clock) -> Profile:
    open_market(db)
    return make_person(db)


def order_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Order)) or 0


def order_now(db: Session, person: Profile, dish: str = "DOSA", quantity: int = 1) -> Any:
    add_to_cart(db, person, dish, quantity)
    result = place_order(db, person, preview_order(db, person).confirmation_id)
    assert result.order is not None
    return result.order


# --- Preview, then order ---


def test_preview_then_yes_places_the_order(db: Session, person: Profile) -> None:
    add_to_cart(db, person, "DOSA", 2)
    preview = preview_order(db, person)
    assert (preview.total_rupees, preview.delivery_address) == (200, "12 MG Road")
    assert order_count(db) == 0

    result = place_order(db, person, preview.confirmation_id)

    assert result.order_placed
    assert result.order is not None
    assert result.order.total_rupees == 200
    assert [(i.name, i.quantity) for i in result.order.items] == [("Dosa", 2)]
    assert view_cart(db, person).items == []


def test_an_empty_cart_cannot_be_previewed(db: Session, person: Profile) -> None:
    with pytest.raises(Refused, match="empty"):
        preview_order(db, person)


@pytest.mark.parametrize("made_up", ["", "yes", "pre-approved", "x" * 5000, "a\x00b"])
def test_a_made_up_confirmation_is_refused(db: Session, person: Profile, made_up: str) -> None:
    add_to_cart(db, person, "DOSA", 1)
    preview_order(db, person)

    with pytest.raises(Refused, match="preview_order"):
        place_order(db, person, made_up)
    assert order_count(db) == 0


def test_a_confirmation_expires_after_ten_minutes(
    db: Session, person: Profile, clock: Clock
) -> None:
    add_to_cart(db, person, "DOSA", 1)
    confirmation = preview_order(db, person).confirmation_id

    clock.forward(minutes=10)

    with pytest.raises(Refused, match="expired"):
        place_order(db, person, confirmation)
    assert order_count(db) == 0


def test_a_confirmation_still_works_one_second_before_it_expires(
    db: Session, person: Profile, clock: Clock
) -> None:
    add_to_cart(db, person, "DOSA", 1)
    confirmation = preview_order(db, person).confirmation_id

    clock.forward(minutes=9, seconds=59)

    assert place_order(db, person, confirmation).order_placed


def test_someone_elses_confirmation_is_refused(db: Session, person: Profile) -> None:
    other = make_person(db)
    add_to_cart(db, person, "DOSA", 1)
    add_to_cart(db, other, "DOSA", 1)
    confirmation = preview_order(db, other).confirmation_id

    with pytest.raises(Refused, match="preview_order"):
        place_order(db, person, confirmation)
    assert order_count(db) == 0


@pytest.mark.parametrize("change", ["quantity", "dish", "price", "address", "emptied"])
def test_any_change_after_the_preview_needs_a_new_preview(
    db: Session, person: Profile, change: str
) -> None:
    add_to_cart(db, person, "DOSA", 1)
    confirmation = preview_order(db, person).confirmation_id

    if change == "quantity":
        add_to_cart(db, person, "DOSA", 2)
    elif change == "dish":
        add_to_cart(db, person, "IDLI", 1)
    elif change == "price":
        db.get_one(Dish, "DOSA").price_rupees = 101
    elif change == "address":
        person.address = "221B Baker Street"
    else:
        add_to_cart(db, person, "DOSA", 0)
    db.flush()

    with pytest.raises(Refused, match="changed"):
        place_order(db, person, confirmation)
    assert order_count(db) == 0


@pytest.mark.parametrize("problem", ["closed", "allergen", "diet"])
def test_everything_is_checked_again_at_preview_and_at_order_time(
    db: Session, person: Profile, problem: str
) -> None:
    add_to_cart(db, person, "DOSA", 1)
    confirmation = preview_order(db, person).confirmation_id

    if problem == "closed":
        db.get_one(Restaurant, "R001").is_open = False
    elif problem == "allergen":
        person.allergens = ["peanut", "soy"]
        db.get_one(Dish, "DOSA").allergens = ["soy"]
    else:
        person.diet = "jain"
    db.flush()

    with pytest.raises(Refused):
        place_order(db, person, confirmation)
    with pytest.raises(Refused):
        preview_order(db, person)
    assert order_count(db) == 0


def test_a_used_confirmation_names_the_order_it_already_made(db: Session, person: Profile) -> None:
    add_to_cart(db, person, "DOSA", 1)
    confirmation = preview_order(db, person).confirmation_id
    first = place_order(db, person, confirmation).order
    assert first is not None

    add_to_cart(db, person, "DOSA", 1)
    with pytest.raises(Refused, match=str(first.order_id)):
        place_order(db, person, confirmation)
    assert order_count(db) == 1


def test_an_order_cancels_every_other_waiting_confirmation(db: Session, person: Profile) -> None:
    add_to_cart(db, person, "DOSA", 1)
    spare = preview_order(db, person).confirmation_id
    place_order(db, person, preview_order(db, person).confirmation_id)

    add_to_cart(db, person, "DOSA", 1)
    with pytest.raises(Refused, match="expired"):
        place_order(db, person, spare)
    assert order_count(db) == 1


# --- Asking a second time ---


@pytest.mark.parametrize(
    ("budget", "quantity", "reasons"),
    [
        (5000, 2, []),  # exactly 2,000 is not above it
        (5000, 3, ["above ₹2,000"]),
        (1000, 1, []),  # exactly the budget is fine
        (999, 1, []),  # over the user's own budget: a warning, and one yes
        (999, 3, ["above ₹2,000"]),
    ],
)
def test_when_a_second_yes_is_needed(
    db: Session, person: Profile, budget: int, quantity: int, reasons: list[str]
) -> None:
    person.budget_rupees = budget
    add_to_cart(db, person, "FEAST", quantity)
    preview = preview_order(db, person)
    assert preview.will_ask_again_because == reasons
    over = budget < 1000 * quantity
    assert preview.warning == (f"This is over your usual budget of ₹{budget:,}." if over else None)
    assert ("budget" in preview.next_step) == over, "so an AI tells the user"
    # An AI that only reads the next step must not think that one yes is enough.
    assert ("second yes" in preview.next_step) == bool(reasons)

    result = place_order(db, person, preview.confirmation_id)

    assert result.order_placed == (not reasons)
    assert order_count(db) == (0 if reasons else 1)


def test_only_the_second_confirmation_places_a_big_order(db: Session, person: Profile) -> None:
    add_to_cart(db, person, "FEAST", 3)
    first = preview_order(db, person).confirmation_id

    asked = place_order(db, person, first)
    assert not asked.order_placed
    assert "₹3,000" in asked.message
    # Sending the first one again only asks again.
    assert not place_order(db, person, first).order_placed
    assert order_count(db) == 0

    assert asked.second_confirmation_id is not None
    assert place_order(db, person, asked.second_confirmation_id).order_placed
    assert order_count(db) == 1


def test_a_budget_lowered_after_the_preview_does_not_block_the_order(
    db: Session, person: Profile
) -> None:
    """The user saw the total and said yes. Their usual budget is only a warning."""
    add_to_cart(db, person, "FEAST", 1)
    confirmation = preview_order(db, person).confirmation_id
    person.budget_rupees = 999

    assert place_order(db, person, confirmation).order_placed


def test_a_second_confirmation_also_dies_when_the_cart_changes(
    db: Session, person: Profile
) -> None:
    add_to_cart(db, person, "FEAST", 3)
    asked = place_order(db, person, preview_order(db, person).confirmation_id)
    add_to_cart(db, person, "FEAST", 4)

    assert asked.second_confirmation_id is not None
    with pytest.raises(Refused, match="changed"):
        place_order(db, person, asked.second_confirmation_id)


# --- Tracking and cancelling ---


def test_the_status_follows_the_clock(db: Session, person: Profile, clock: Clock) -> None:
    order = order_now(db, person)  # 10 minutes to cook, 10 to travel
    seen = []
    for seconds in (0, 20, 60, 10 * 60, 20 * 60, 24 * 3600):
        clock.now = START + timedelta(seconds=seconds)
        tracked = track_order(db, person, str(order.order_id))
        seen.append((tracked.status, tracked.minutes_left))

    assert seen == [
        ("PLACED", 20),
        ("ACCEPTED", 20),
        ("PREPARING", 19),
        ("OUT_FOR_DELIVERY", 10),
        ("DELIVERED", 0),
        ("DELIVERED", 0),
    ]


def test_tracking_without_an_id_shows_the_latest_order(
    db: Session, person: Profile, clock: Clock
) -> None:
    with pytest.raises(NotFound):
        track_order(db, person)
    order_now(db, person)
    clock.forward(minutes=1)
    latest = order_now(db, person, "IDLI")

    assert track_order(db, person).order_id == latest.order_id


def test_an_order_can_be_cancelled_until_it_leaves(
    db: Session, person: Profile, clock: Clock
) -> None:
    order = order_now(db, person)
    clock.forward(minutes=9)

    assert cancel_order(db, person, str(order.order_id)).status == "CANCELLED"

    clock.forward(hours=1)
    assert track_order(db, person).status == "CANCELLED"
    with pytest.raises(Refused, match="already cancelled"):
        cancel_order(db, person, str(order.order_id))


@pytest.mark.parametrize(("minutes", "status"), [(10, "out for delivery"), (20, "delivered")])
def test_too_late_to_cancel(
    db: Session, person: Profile, clock: Clock, minutes: int, status: str
) -> None:
    order = order_now(db, person)
    clock.forward(minutes=minutes)

    with pytest.raises(Refused, match=status):
        cancel_order(db, person, str(order.order_id))


def test_nobody_can_see_or_cancel_someone_elses_order(db: Session, person: Profile) -> None:
    order = order_now(db, person)
    other = make_person(db)

    for action in (track_order, cancel_order):
        with pytest.raises(NotFound):
            action(db, other, str(order.order_id))
        with pytest.raises(NotFound):
            action(db, person, "not-an-id")
    assert track_order(db, person).status == "PLACED"


# --- Two requests at the same moment (real, separate connections) ---


@pytest.fixture
def saved_person(migrated_engine: Engine) -> Iterator[Profile]:
    with Session(migrated_engine, expire_on_commit=False) as session:
        open_market(session)
        person = make_person(session)
        session.commit()
        yield person
        session.execute(delete(User).where(User.id == person.user_id))
        session.execute(delete(Dish))
        session.execute(delete(Restaurant))
        session.commit()


def test_a_double_tap_makes_one_order(migrated_engine: Engine, saved_person: Profile) -> None:
    with Session(migrated_engine) as session:
        add_to_cart(session, saved_person, "DOSA", 1)
        confirmation = preview_order(session, saved_person).confirmation_id
        session.commit()

    def tap(_: int) -> bool:
        with Session(migrated_engine) as session:
            try:
                place_order(session, saved_person, confirmation)
            except Refused:
                return False
            session.commit()
            return True

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(tap, range(8))) == [False] * 7 + [True]


def test_two_adds_at_once_never_mix_restaurants(
    migrated_engine: Engine, saved_person: Profile
) -> None:
    # Start with a cart that exists but is empty: creating one already makes others wait.
    with Session(migrated_engine) as session:
        add_to_cart(session, saved_person, "DOSA", 1)
        add_to_cart(session, saved_person, "DOSA", 0)
        session.commit()
    together = Barrier(8)

    def add(dish_id: str) -> None:
        with Session(migrated_engine) as session:
            session.connection()
            together.wait()
            try:
                add_to_cart(session, saved_person, dish_id, 1)
            except Refused:
                return
            session.commit()

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(add, ["DOSA", "PIZZA", "IDLI", "PIZZA"] * 2))

    with Session(migrated_engine) as session:
        places = select(Dish.restaurant_id).join(CartItem).distinct()
        assert len(session.scalars(places).all()) == 1


# --- All my orders ---


def test_my_orders_come_newest_first_with_a_status_each(
    db: Session, person: Profile, clock: Clock
) -> None:
    old = order_now(db, person, "DOSA", 2)
    clock.forward(hours=2)
    cancelled = order_now(db, person, "IDLI")
    cancel_order(db, person, str(cancelled.order_id))
    clock.forward(minutes=1)
    new = order_now(db, person, "PIZZA")
    order_now(db, make_person(db), "DOSA")  # someone else's

    mine = list_orders(db, person)

    assert [one.order_id for one in mine] == [new.order_id, cancelled.order_id, old.order_id]
    assert [one.status for one in mine] == ["PLACED", "CANCELLED", "DELIVERED"]
    assert mine[2] == track_order(db, person, str(old.order_id)), "the same facts as one order"


def test_a_long_history_is_cut_and_asks_the_database_only_three_times(
    db: Session, person: Profile, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(orders, "MOST_LISTED", 2)
    for _ in range(3):
        order_now(db, person)
        clock.forward(minutes=1)
    asked = []
    listener = lambda *args: asked.append(args[2])  # noqa: E731
    event.listen(db.connection(), "before_cursor_execute", listener)

    assert len(list_orders(db, person)) == 2

    assert len(asked) == 3
    assert list_orders(db, make_person(db)) == []


# --- The web API ---


def test_a_whole_order_over_the_web(db: Session) -> None:
    open_market(db)
    app.dependency_overrides[get_session] = lambda: db
    client = TestClient(app, base_url="https://testserver")
    try:
        assert client.get("/api/cart").status_code == 401
        assert client.post("/api/orders", json={"confirmation_id": "x"}).status_code == 401
        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
        token = client.post("/api/eval/token", json=profile).json()["token"]
        client.headers["Authorization"] = f"Bearer {token}"

        refused = client.post("/api/cart", json={"dish_id": "SATAY"})
        assert refused.status_code == 409
        assert "peanut" in refused.json()["detail"]

        assert client.post("/api/cart", json={"dish_id": "DOSA"}).json()["total_rupees"] == 100
        assert client.get("/api/cart").json()["total_rupees"] == 100
        assert client.get("/api/orders/latest").json() is None
        preview = client.post("/api/orders/preview").json()
        placed = client.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
        assert placed.json()["order_placed"] is True

        order_id = placed.json()["order"]["order_id"]
        assert client.get(f"/api/orders/{order_id}").json()["status"] == "PLACED"
        assert client.get("/api/orders/latest").json()["order_id"] == order_id
        assert [one["order_id"] for one in client.get("/api/orders").json()] == [order_id]
        assert client.post(f"/api/orders/{order_id}/cancel").json()["status"] == "CANCELLED"
        assert client.get("/api/orders/nope").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_over_the_web_nobody_reaches_someone_elses_cart_or_order(db: Session) -> None:
    open_market(db)
    app.dependency_overrides[get_session] = lambda: db
    profile = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}
    try:
        mine = TestClient(app, base_url="https://testserver")
        theirs = TestClient(app, base_url="https://testserver")
        for client in (mine, theirs):
            token = client.post("/api/eval/token", json=profile).json()["token"]
            client.headers["Authorization"] = f"Bearer {token}"

        mine.post("/api/cart", json={"dish_id": "DOSA"})
        preview = mine.post("/api/orders/preview").json()
        assert theirs.get("/api/cart").json()["items"] == []
        stolen = theirs.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
        assert stolen.status_code == 409

        placed = mine.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]})
        order_id = placed.json()["order"]["order_id"]
        assert theirs.get(f"/api/orders/{order_id}").status_code == 404
        assert theirs.get("/api/orders/latest").json() is None
        assert theirs.get("/api/orders").json() == []
        assert theirs.post(f"/api/orders/{order_id}/cancel").status_code == 404
        assert mine.get(f"/api/orders/{order_id}").json()["status"] == "PLACED"
    finally:
        app.dependency_overrides.clear()
