"""The database itself must refuse bad data, even if our code has a bug."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    ApiToken,
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Profile,
    Restaurant,
    User,
)
from tests.conftest import alembic_config

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def make_restaurant(**changes: Any) -> Restaurant:
    values: dict[str, Any] = {
        "id": "R001",
        "name": "Chaat Hub 1",
        "city": "Bengaluru",
        "cuisine": "South Indian",
        "description": "Cooked fresh.",
        "injection_flag": False,
        "lat": 13.0,
        "lng": 77.6,
        "rating": 4.7,
        "open_hours": "10:00-23:00",
        "is_open": True,
        "price_band": 2,
    }
    return Restaurant(**(values | changes))


def make_dish(**changes: Any) -> Dish:
    values: dict[str, Any] = {
        "id": "D0001",
        "restaurant_id": "R001",
        "name": "Mysore Masala Dosa",
        "veg_type": "veg",
        "jain_friendly": False,
        "spice_level": 4,
        "allergens": [],
        "price_rupees": 343,
        "prep_minutes": 10,
        "rating": 4.1,
    }
    return Dish(**(values | changes))


def make_user(email: str = "a@example.com") -> User:
    return User(email=email, password_hash="hash")


def add(db: Session, *rows: Any) -> None:
    for row in rows:
        db.add(row)
        db.flush()


def make_order(db: Session, user: User, confirmation_id: str = "c1") -> Order:
    """Save a confirmation, and return an order that uses it (not saved yet)."""
    add(
        db,
        OrderConfirmation(
            id=confirmation_id,
            user_id=user.id,
            cart_hash="x",
            total_rupees=343,
            expires_at=NOW + timedelta(minutes=10),
        ),
    )
    return Order(
        user_id=user.id,
        restaurant_id="R001",
        confirmation_id=confirmation_id,
        total_rupees=343,
        prep_minutes=10,
        travel_minutes=12,
        delivery_address="1 MG Road",
        placed_at=NOW,
    )


def test_migrations_match_the_models(db: Session) -> None:
    command.check(alembic_config(db.connection()))


@pytest.mark.parametrize(
    "bad",
    [
        {"veg_type": "vegan-ish"},
        {"spice_level": 6},
        {"price_rupees": 0},
        {"prep_minutes": 0},
        {"allergens": ["mystery"]},
        {"allergens": None},
        {"jain_friendly": None},
        {"restaurant_id": "R999"},
        {"veg_type": "nonveg", "jain_friendly": True},
    ],
)
def test_bad_dishes_are_refused(db: Session, bad: dict[str, Any]) -> None:
    add(db, make_restaurant())

    with pytest.raises(IntegrityError):
        add(db, make_dish(**bad))


def test_dish_allergens_come_back_as_a_list(db: Session) -> None:
    add(db, make_restaurant(), make_dish(allergens=["dairy", "tree_nut"]))
    db.expire_all()

    assert db.scalars(select(Dish)).one().allergens == ["dairy", "tree_nut"]


def test_two_users_cannot_share_an_email(db: Session) -> None:
    add(db, make_user("a@example.com"))

    with pytest.raises(IntegrityError):
        add(db, make_user("a@example.com"))


def test_emails_must_be_lowercase_so_one_person_gets_one_account(db: Session) -> None:
    with pytest.raises(IntegrityError):
        add(db, make_user("A@Example.com"))


def test_test_users_need_no_email_or_password(db: Session) -> None:
    add(db, User(is_eval=True), User(is_eval=True))

    assert len(db.scalars(select(User)).all()) == 2


def test_real_users_need_an_email_and_password(db: Session) -> None:
    with pytest.raises(IntegrityError):
        add(db, User(email="a@example.com"))


def test_unknown_diet_is_refused(db: Session) -> None:
    user = make_user()
    add(db, user)

    with pytest.raises(IntegrityError):
        add(
            db,
            Profile(
                user_id=user.id,
                address="1 MG Road",
                city="Bengaluru",
                lat=13.0,
                lng=77.6,
                diet="keto",
                allergens=[],
                budget_rupees=500,
            ),
        )


def test_cart_refuses_a_quantity_of_zero(db: Session) -> None:
    user = make_user()
    add(db, make_restaurant(), make_dish(), user)
    add(db, Cart(user_id=user.id, restaurant_id="R001"))

    with pytest.raises(IntegrityError):
        add(db, CartItem(user_id=user.id, dish_id="D0001", quantity=0))


def test_one_confirmation_can_never_create_two_orders(db: Session) -> None:
    user = make_user()
    add(db, make_restaurant(), user)
    first = make_order(db, user)
    add(db, first)

    with pytest.raises(IntegrityError):
        add(
            db,
            Order(
                user_id=user.id,
                restaurant_id="R001",
                confirmation_id=first.confirmation_id,
                total_rupees=343,
                prep_minutes=10,
                travel_minutes=12,
                delivery_address="1 MG Road",
                placed_at=NOW,
            ),
        )


def test_an_order_cannot_use_another_users_confirmation(db: Session) -> None:
    owner, thief = make_user("a@example.com"), make_user("b@example.com")
    add(db, make_restaurant(), owner, thief)
    order = make_order(db, owner)
    order.user_id = thief.id

    with pytest.raises(IntegrityError):
        add(db, order)


@pytest.mark.parametrize("table", ["order_confirmations", "orders"])
def test_totals_must_be_positive(db: Session, table: str) -> None:
    user = make_user()
    add(db, make_restaurant(), user)
    add(db, make_order(db, user))

    with pytest.raises(IntegrityError):
        db.execute(text(f"update {table} set total_rupees = 0"))  # noqa: S608 (fixed names)


def test_deleting_a_user_removes_everything_they_own(db: Session) -> None:
    user = make_user()
    add(db, make_restaurant(), make_dish(), user)
    order = make_order(db, user)
    add(
        db,
        ApiToken(user_id=user.id, token_hash="t", kind="mcp"),
        Cart(user_id=user.id, restaurant_id="R001"),
        CartItem(user_id=user.id, dish_id="D0001", quantity=1),
        order,
    )
    add(
        db,
        OrderItem(order_id=order.id, dish_id="D0001", name="Dosa", price_rupees=343, quantity=1),
    )

    db.delete(user)
    db.flush()
    db.expunge_all()

    for table in (ApiToken, Cart, CartItem, OrderConfirmation, Order, OrderItem):
        assert db.scalars(select(table)).all() == []
