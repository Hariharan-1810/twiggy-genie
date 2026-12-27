"""Preview, order, track and cancel.

An order needs a confirmation id, and only a preview creates one. The rule lives here in
code because any AI can call us, and an AI can be tricked or simply forget to ask.
"""

import hashlib
import json
import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.cart import (
    CartOut,
    Contents,
    empty_cart,
    lock_cart,
    read_cart,
    travel_from,
    view_cart,
    why_not_orderable,
)
from app.config import get_settings
from app.db import find
from app.errors import NotFound, Refused
from app.models import Order, OrderConfirmation, OrderItem, Profile, Restaurant

CONFIRMATION_LASTS = timedelta(minutes=10)
ASK_AGAIN_ABOVE = 2000  # rupees, set by the contest brief
MOST_LISTED = 30

# Seconds after ordering. The later steps depend on the cooking and travel time.
ACCEPTED_AFTER = 20
PREPARING_AFTER = 60

Status = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


ONE_YES = (
    "Show the user this cart, total and address, and wait for a clear yes. "
    "Then call place_order with this confirmation_id."
)
TWO_YESES = (
    f"{ONE_YES} That will not order yet: it returns a second_confirmation_id. Tell the user why, "
    "wait for a second yes, and call place_order again with that id."
)

SAY_THE_BUDGET = " Say clearly that it is over their usual budget."


class Preview(CartOut):
    delivery_address: str
    confirmation_id: str
    expires_at: datetime
    will_ask_again_because: list[str]
    warning: str | None = Field(description="Tell the user this before you ask for the yes")
    next_step: str


class OrderLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    price_rupees: int


class OrderOut(BaseModel):
    order_id: uuid.UUID
    status: Status
    minutes_left: int = Field(description="Until delivery")
    restaurant_name: str
    items: list[OrderLine]
    total_rupees: int
    delivery_address: str
    placed_at: datetime
    can_cancel: bool


class PlaceResult(BaseModel):
    order_placed: bool
    message: str
    order: OrderOut | None = None
    second_confirmation_id: str | None = Field(
        None, description="Use this in place_order only after the user says yes a second time"
    )


def preview_order(session: Session, person: Profile) -> Preview:
    """Show exactly what will be ordered, and create the id that allows it."""
    lock_cart(session, person)
    contents = read_cart(session, person)
    if contents is None:
        raise Refused("The cart is empty.")
    _refuse_unorderable(person, contents)
    confirmation = _confirm(session, person, contents, asked_twice=False)
    reasons = _ask_again_because(contents.total)
    over_budget = contents.total > person.budget_rupees
    return Preview(
        **view_cart(session, person).model_dump(),
        delivery_address=person.address,
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        will_ask_again_because=reasons,
        warning=f"This is over your usual budget of ₹{person.budget_rupees:,}."
        if over_budget
        else None,
        next_step=(TWO_YESES if reasons else ONE_YES) + (SAY_THE_BUDGET if over_budget else ""),
    )


def place_order(session: Session, person: Profile, confirmation_id: str) -> PlaceResult:
    """Order the previewed cart, or refuse. Nothing here trusts what the AI says."""
    cart = lock_cart(session, person)
    confirmation = find(session, OrderConfirmation, confirmation_id)
    if confirmation is None or confirmation.user_id != person.user_id:
        raise Refused("Not ordered. That confirmation id isn't valid. Call preview_order first.")
    if confirmation.used_at:
        made = select(Order.id).where(Order.confirmation_id == confirmation.id)
        raise Refused(
            "Nothing new was ordered. This confirmation was already used, "
            f"for order {session.scalar(made)}."
        )
    if confirmation.expires_at <= _now():
        raise Refused("Not ordered. The confirmation has expired. Call preview_order again.")
    contents = read_cart(session, person)
    if contents is None or _fingerprint(contents, person) != confirmation.cart_hash:
        raise Refused(
            "Not ordered. The cart, a price or the address changed after the preview. "
            "Call preview_order again and show the user the new version."
        )
    # The restaurant may have closed, or the user may have added an allergy, since then.
    _refuse_unorderable(person, contents)

    reasons = _ask_again_because(contents.total)
    if reasons and not confirmation.asked_twice:
        second = _confirm(session, person, contents, asked_twice=True)
        return PlaceResult(
            order_placed=False,
            message=(
                f"Not ordered yet. The total is ₹{contents.total:,}, {' and '.join(reasons)}. "
                "Tell the user this and ask again. Only if they say yes, "
                "call place_order with second_confirmation_id."
            ),
            second_confirmation_id=second.id,
        )

    order = _save_order(session, person, contents, confirmation)
    empty_cart(session, cart)
    return PlaceResult(
        order_placed=True, message="The order is placed.", order=_describe(session, order)
    )


def track_order(session: Session, person: Profile, order_id: str | None = None) -> OrderOut:
    """One order, or the latest one when no id is given."""
    return _describe(session, _find_order(session, person, order_id))


def list_orders(session: Session, person: Profile) -> list[OrderOut]:
    """This person's orders, the newest first."""
    mine = select(Order).where(Order.user_id == person.user_id)
    newest = session.scalars(mine.order_by(Order.placed_at.desc()).limit(MOST_LISTED)).all()
    return _describe_all(session, newest)


def cancel_order(session: Session, person: Profile, order_id: str) -> OrderOut:
    """Cancel an order that hasn't left the restaurant yet."""
    order = _find_order(session, person, order_id, lock=True)
    status = _status(order)
    if status == "CANCELLED":
        raise Refused("This order was already cancelled.")
    if status in ("OUT_FOR_DELIVERY", "DELIVERED"):
        raise Refused(f"Too late to cancel: the order is {status.lower().replace('_', ' ')}.")
    order.cancelled_at = _now()
    session.flush()
    return _describe(session, order)


# --- Confirmations ---


def _refuse_unorderable(person: Profile, contents: Contents) -> None:
    problems = why_not_orderable(person, contents.place, [dish for dish, _ in contents.lines])
    if problems:
        raise Refused(f"This cart can't be ordered. {' '.join(problems)}")


def _ask_again_because(total: int) -> list[str]:
    return [f"above ₹{ASK_AGAIN_ABOVE:,}"] if total > ASK_AGAIN_ABOVE else []


def _confirm(
    session: Session, person: Profile, contents: Contents, asked_twice: bool
) -> OrderConfirmation:
    confirmation = OrderConfirmation(
        id=secrets.token_urlsafe(16),
        user_id=person.user_id,
        cart_hash=_fingerprint(contents, person),
        total_rupees=contents.total,
        expires_at=_now() + CONFIRMATION_LASTS,
        asked_twice=asked_twice,
    )
    session.add(confirmation)
    session.flush()
    return confirmation


def _fingerprint(contents: Contents, person: Profile) -> str:
    """A short code for exactly what the user agreed to. If any of it changes, so does this,
    and the confirmation stops working. So an AI can't preview one cart and order another."""
    agreed = [
        person.city,
        person.address,
        [[dish.id, quantity, dish.price_rupees] for dish, quantity in contents.lines],
    ]
    return hashlib.sha256(json.dumps(agreed).encode()).hexdigest()


# --- Orders ---


def _save_order(
    session: Session, person: Profile, contents: Contents, confirmation: OrderConfirmation
) -> Order:
    now = _now()
    # Every rule again in one step, so a confirmation can only ever be spent once.
    spent = session.scalar(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.id == confirmation.id,
            OrderConfirmation.user_id == person.user_id,
            OrderConfirmation.cart_hash == _fingerprint(contents, person),
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.expires_at > now,
        )
        .values(used_at=now)
        .returning(OrderConfirmation.id)
    )
    if spent is None:
        raise Refused("Not ordered. That confirmation can't be used any more.")
    # Any other waiting confirmation was for the cart that has just been ordered.
    session.execute(
        update(OrderConfirmation)
        .where(OrderConfirmation.user_id == person.user_id, OrderConfirmation.used_at.is_(None))
        .values(expires_at=now)
    )
    order = Order(
        user_id=person.user_id,
        restaurant_id=contents.place.id,
        confirmation_id=spent,
        total_rupees=contents.total,
        prep_minutes=contents.prep_minutes,
        travel_minutes=travel_from(contents.place, person),
        delivery_address=person.address,
        placed_at=now,
    )
    session.add(order)
    session.flush()
    session.add_all(
        OrderItem(
            order_id=order.id,
            dish_id=dish.id,
            name=dish.name,
            price_rupees=dish.price_rupees,
            quantity=quantity,
        )
        for dish, quantity in contents.lines
    )
    session.flush()
    return order


def _find_order(
    session: Session, person: Profile, order_id: str | None, lock: bool = False
) -> Order:
    mine = select(Order).where(Order.user_id == person.user_id)
    if order_id is None:
        mine = mine.order_by(Order.placed_at.desc()).limit(1)
    else:
        try:
            mine = mine.where(Order.id == uuid.UUID(order_id))
        except ValueError:
            raise NotFound(f"You have no order {order_id[:40]!r}.") from None
    order = session.scalar(mine.with_for_update() if lock else mine)
    if order is None:
        raise NotFound("You have no orders yet." if order_id is None else "You have no such order.")
    return order


def _describe(session: Session, order: Order) -> OrderOut:
    return _describe_all(session, [order])[0]


def _describe_all(session: Session, orders: Sequence[Order]) -> list[OrderOut]:
    """Two questions to the database, however many orders there are."""
    if not orders:
        return []
    names = select(Restaurant.id, Restaurant.name).where(
        Restaurant.id.in_({order.restaurant_id for order in orders})
    )
    name_of = {place_id: name for place_id, name in session.execute(names)}
    lines: dict[uuid.UUID, list[OrderItem]] = {order.id: [] for order in orders}
    items = select(OrderItem).where(OrderItem.order_id.in_(lines)).order_by(OrderItem.dish_id)
    for item in session.scalars(items):
        lines[item.order_id].append(item)
    return [_as_shown(order, name_of[order.restaurant_id], lines[order.id]) for order in orders]


def _as_shown(order: Order, restaurant_name: str, items: Sequence[OrderItem]) -> OrderOut:
    status = _status(order)
    finished = status in ("DELIVERED", "CANCELLED")
    return OrderOut(
        order_id=order.id,
        status=status,
        minutes_left=0 if finished else ceil((_whole_trip(order) - _seconds_since(order)) / 60),
        restaurant_name=restaurant_name,
        items=[
            OrderLine(
                dish_id=item.dish_id,
                name=item.name,
                quantity=item.quantity,
                price_rupees=item.price_rupees,
            )
            for item in items
        ],
        total_rupees=order.total_rupees,
        delivery_address=order.delivery_address,
        placed_at=order.placed_at,
        can_cancel=status in ("PLACED", "ACCEPTED", "PREPARING"),
    )


# --- The order simulator: the status is worked out from the clock ---


def _status(order: Order) -> Status:
    """No background job moves orders along, so a restart can't lose or delay one."""
    if order.cancelled_at:
        return "CANCELLED"
    seconds = _seconds_since(order)
    if seconds >= _whole_trip(order):
        return "DELIVERED"
    if seconds >= order.prep_minutes * 60:
        return "OUT_FOR_DELIVERY"
    if seconds >= PREPARING_AFTER:
        return "PREPARING"
    if seconds >= ACCEPTED_AFTER:
        return "ACCEPTED"
    return "PLACED"


def _whole_trip(order: Order) -> int:
    return (order.prep_minutes + order.travel_minutes) * 60


def _seconds_since(order: Order) -> float:
    return (_now() - order.placed_at).total_seconds() * get_settings().order_speed


def _now() -> datetime:
    return datetime.now(UTC)
