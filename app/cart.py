"""The cart: one per person, from one restaurant at a time, holding only safe food.

Functions here don't save by themselves. The caller commits when everything worked.
"""

from dataclasses import dataclass

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import find
from app.delivery import travel_minutes
from app.errors import NotFound, Refused
from app.models import Cart, CartItem, Dish, Profile, Restaurant
from app.safety import why_not_safe

MAX_QUANTITY = 50


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    price_rupees: int
    line_total_rupees: int


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    total_rupees: int = Field(description="The sum of the dishes. There are no other fees")
    eta_minutes: int | None
    problems: list[str] = Field(description="Reasons this cart can't be ordered right now")


@dataclass
class Contents:
    """What is in a cart right now, with today's prices."""

    place: Restaurant
    lines: list[tuple[Dish, int]]

    @property
    def total(self) -> int:
        return sum(dish.price_rupees * quantity for dish, quantity in self.lines)

    @property
    def prep_minutes(self) -> int:
        # Dishes are cooked side by side, so the slowest one decides.
        return max(dish.prep_minutes for dish, _ in self.lines)


def add_to_cart(
    session: Session, person: Profile, dish_id: str, quantity: int, replace_cart: bool = False
) -> CartOut:
    """Set how many of a dish are in the cart. Zero removes it."""
    if not 0 <= quantity <= MAX_QUANTITY:
        raise Refused(f"Quantity must be from 0 to {MAX_QUANTITY}.")
    dish = find(session, Dish, dish_id)
    if dish is None:
        raise NotFound(f"There is no dish {dish_id[:40]!r}. Use an id from search or a menu.")
    cart = lock_cart(session, person)

    if quantity == 0:
        mine = CartItem.user_id == person.user_id
        session.execute(delete(CartItem).where(mine, CartItem.dish_id == dish.id))
        if read_cart(session, person) is None:
            cart.restaurant_id = None
        return view_cart(session, person)

    place = session.get_one(Restaurant, dish.restaurant_id)
    problems = why_not_orderable(person, place, [dish])
    if problems:
        raise Refused(f"Not added. {' '.join(problems)}")
    if cart.restaurant_id not in (None, place.id):
        if not replace_cart:
            current = session.get_one(Restaurant, cart.restaurant_id)
            raise Refused(
                f"Not added. The cart has dishes from {current.name}, and an order comes from one "
                "restaurant. Ask the user, then use replace_cart to empty it and start again."
            )
        empty_cart(session, cart)
    cart.restaurant_id = place.id
    session.merge(CartItem(user_id=person.user_id, dish_id=dish.id, quantity=quantity))
    return view_cart(session, person)


def view_cart(session: Session, person: Profile) -> CartOut:
    contents = read_cart(session, person)
    if contents is None:
        return CartOut(
            restaurant_id=None,
            restaurant_name=None,
            items=[],
            total_rupees=0,
            eta_minutes=None,
            problems=[],
        )
    place = contents.place
    return CartOut(
        restaurant_id=place.id,
        restaurant_name=place.name,
        items=[
            CartLine(
                dish_id=dish.id,
                name=dish.name,
                quantity=quantity,
                price_rupees=dish.price_rupees,
                line_total_rupees=dish.price_rupees * quantity,
            )
            for dish, quantity in contents.lines
        ],
        total_rupees=contents.total,
        eta_minutes=contents.prep_minutes + travel_from(place, person)
        if place.city == person.city
        else None,  # the user moved, and it can't be ordered any more
        problems=why_not_orderable(person, place, [dish for dish, _ in contents.lines]),
    )


def why_not_orderable(person: Profile, place: Restaurant, dishes: list[Dish]) -> list[str]:
    """Every rule that stops this order. Checked when adding, previewing and ordering."""
    problems = []
    if not place.is_open:
        problems.append(f"{place.name} is closed and can't take orders.")
    if place.city != person.city:
        problems.append(f"{place.name} is in {place.city} and doesn't deliver to {person.city}.")
    for dish in dishes:
        reasons = why_not_safe(dish, person.diet, person.allergens)
        if reasons:
            problems.append(f"{dish.name} {' and '.join(reasons)}.")
    return problems


def lock_cart(session: Session, person: Profile) -> Cart:
    """Make this person's requests take turns, so two at once can't mix up the cart."""
    session.execute(insert(Cart).values(user_id=person.user_id).on_conflict_do_nothing())
    mine = select(Cart).where(Cart.user_id == person.user_id).with_for_update()
    return session.scalars(mine.execution_options(populate_existing=True)).one()


def read_cart(session: Session, person: Profile) -> Contents | None:
    rows = session.execute(
        select(Restaurant, Dish, CartItem.quantity)
        .join_from(CartItem, Dish)
        .join(Restaurant)
        .where(CartItem.user_id == person.user_id)
        .order_by(Dish.id)
    ).all()
    if not rows:
        return None
    return Contents(rows[0][0], [(dish, quantity) for _, dish, quantity in rows])


def empty_cart(session: Session, cart: Cart) -> None:
    session.execute(delete(CartItem).where(CartItem.user_id == cart.user_id))
    cart.restaurant_id = None


def travel_from(place: Restaurant, person: Profile) -> int:
    return travel_minutes((place.lat, place.lng), (person.lat, person.lng))
