"""A tiny food market for the cart and order tests."""

from typing import Any

from sqlalchemy.orm import Session

from app.models import Profile, User
from app.profile import CITY_CENTRES
from tests.test_models import add, make_dish, make_restaurant


def open_market(db: Session) -> None:
    add(
        db,
        make_restaurant(id="R001", name="Chaat Hub"),
        make_restaurant(id="R002", name="Royal Point"),
        make_restaurant(id="R003", name="Sleepy Corner", is_open=False),
        make_restaurant(id="R004", name="Pune Tadka", city="Pune"),
        make_dish(id="DOSA", name="Dosa", price_rupees=100, prep_minutes=10),
        make_dish(id="IDLI", name="Idli", price_rupees=60, prep_minutes=20, jain_friendly=True),
        make_dish(id="SATAY", name="Satay", allergens=["peanut"]),
        make_dish(id="OMELETTE", name="Omelette", veg_type="egg", allergens=["egg"]),
        make_dish(id="FEAST", name="Feast", price_rupees=1000),
        make_dish(id="PIZZA", name="Pizza", restaurant_id="R002", price_rupees=200),
        make_dish(id="CLOSED", name="Closed Curry", restaurant_id="R003"),
        make_dish(id="FAR", name="Far Fritters", restaurant_id="R004"),
    )


def make_person(db: Session, **changes: Any) -> Profile:
    """A vegetarian in Bengaluru with a peanut allergy."""
    user = User(is_eval=True)
    add(db, user)
    lat, lng = CITY_CENTRES["Bengaluru"]
    values: dict[str, Any] = {
        "user_id": user.id,
        "address": "12 MG Road",
        "city": "Bengaluru",
        "lat": lat,
        "lng": lng,
        "diet": "veg",
        "allergens": ["peanut"],
        "budget_rupees": 1500,
    }
    person = Profile(**(values | changes))
    add(db, person)
    return person
