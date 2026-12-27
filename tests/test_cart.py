"""The cart refuses anything the user can't safely eat or can't order."""

import pytest
from sqlalchemy.orm import Session

from app.cart import CartOut, add_to_cart, view_cart
from app.errors import NotFound, Refused
from app.models import Dish, Profile, Restaurant
from app.profile import CITY_CENTRES
from tests.shop import make_person, open_market


@pytest.fixture
def person(db: Session) -> Profile:
    open_market(db)
    return make_person(db)


def contents(cart: CartOut) -> dict[str, int]:
    return {item.dish_id: item.quantity for item in cart.items}


def test_a_new_cart_is_empty(db: Session, person: Profile) -> None:
    cart = view_cart(db, person)

    assert (cart.items, cart.total_rupees, cart.restaurant_name) == ([], 0, None)


def test_adding_dishes_works_out_the_total_and_the_delivery_time(
    db: Session, person: Profile
) -> None:
    add_to_cart(db, person, "DOSA", 2)
    cart = add_to_cart(db, person, "IDLI", 1)

    assert contents(cart) == {"DOSA": 2, "IDLI": 1}
    assert cart.total_rupees == 2 * 100 + 60
    assert cart.restaurant_name == "Chaat Hub"
    # Dishes cook side by side, so the slowest one (20) counts, plus 10 of travel.
    assert cart.eta_minutes == 30
    assert view_cart(db, person) == cart


def test_quantity_is_the_new_amount_so_a_repeated_call_changes_nothing(
    db: Session, person: Profile
) -> None:
    add_to_cart(db, person, "DOSA", 1)
    add_to_cart(db, person, "DOSA", 2)  # "make it two"

    assert contents(add_to_cart(db, person, "DOSA", 2)) == {"DOSA": 2}


def test_zero_removes_a_dish_and_an_empty_cart_forgets_its_restaurant(
    db: Session, person: Profile
) -> None:
    add_to_cart(db, person, "DOSA", 1)
    assert contents(add_to_cart(db, person, "DOSA", 0)) == {}

    assert contents(add_to_cart(db, person, "PIZZA", 1)) == {"PIZZA": 1}


@pytest.mark.parametrize(
    ("dish_id", "reason"),
    [
        ("SATAY", "contains peanut"),
        ("OMELETTE", "not vegetarian"),
        ("CLOSED", "closed"),
        ("FAR", "doesn't deliver"),
    ],
)
def test_what_cannot_be_added(db: Session, person: Profile, dish_id: str, reason: str) -> None:
    add_to_cart(db, person, "DOSA", 1)

    # replace_cart must not be a way around the rules either.
    for replace_cart in (False, True):
        with pytest.raises(Refused, match=reason):
            add_to_cart(db, person, dish_id, 1, replace_cart=replace_cart)

    assert contents(view_cart(db, person)) == {"DOSA": 1}


def test_fifty_of_a_dish_is_the_most_allowed(db: Session, person: Profile) -> None:
    assert contents(add_to_cart(db, person, "DOSA", 50)) == {"DOSA": 50}


def test_starting_over_with_the_same_restaurant_keeps_the_cart(
    db: Session, person: Profile
) -> None:
    add_to_cart(db, person, "DOSA", 1)

    assert contents(add_to_cart(db, person, "IDLI", 1, replace_cart=True)) == {"DOSA": 1, "IDLI": 1}


@pytest.mark.parametrize("quantity", [-1, 51, 10**12])
def test_impossible_quantities_are_refused(db: Session, person: Profile, quantity: int) -> None:
    with pytest.raises(Refused, match="0 to 50"):
        add_to_cart(db, person, "DOSA", quantity)


def test_an_unknown_dish_is_not_found(db: Session, person: Profile) -> None:
    with pytest.raises(NotFound):
        add_to_cart(db, person, "D9999", 1)


def test_one_restaurant_at_a_time_unless_the_user_chooses_to_start_over(
    db: Session, person: Profile
) -> None:
    add_to_cart(db, person, "DOSA", 1)

    with pytest.raises(Refused, match="Chaat Hub"):
        add_to_cart(db, person, "PIZZA", 1)
    assert contents(view_cart(db, person)) == {"DOSA": 1}

    assert contents(add_to_cart(db, person, "PIZZA", 1, replace_cart=True)) == {"PIZZA": 1}


def test_a_cart_shows_what_became_a_problem_later(db: Session, person: Profile) -> None:
    add_to_cart(db, person, "DOSA", 1)
    assert view_cart(db, person).problems == []

    db.get_one(Dish, "DOSA").allergens = ["peanut"]
    db.get_one(Restaurant, "R001").is_open = False
    db.flush()

    problems = " ".join(view_cart(db, person).problems)
    assert "contains peanut" in problems
    assert "closed" in problems


def test_carts_are_private(db: Session, person: Profile) -> None:
    other = make_person(db)
    add_to_cart(db, person, "DOSA", 1)

    assert view_cart(db, other).items == []


def test_after_moving_to_another_city_there_is_no_delivery_time(db: Session) -> None:
    """Pune is 700 km from Bengaluru, so the sum would say 2,200 minutes."""
    open_market(db)
    person = make_person(db)
    add_to_cart(db, person, "DOSA", 1)
    person.city, (person.lat, person.lng) = "Pune", CITY_CENTRES["Pune"]
    db.flush()

    cart = view_cart(db, person)

    assert cart.eta_minutes is None
    assert "doesn't deliver to Pune" in cart.problems[0]
