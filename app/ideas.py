"""What to suggest in an empty chat: for this time of day, for this weather, and the usual.

Only dishes that this person can order right now. They pass the same check as the cart, so even
a suggestion never breaks a diet or an allergy.
"""

from datetime import datetime, timedelta, timezone

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.cart import why_not_orderable
from app.models import Dish, Order, OrderItem, Profile, Restaurant
from app.weather import Weather, address_for

INDIA = timezone(timedelta(hours=5, minutes=30))  # all six cities, and no summer time

# From this hour, the dishes that fit, the best first. The night goes on until breakfast.
MEALS = [
    (
        "breakfast",
        5,
        [
            "Idli",
            "Idli Sambar",
            "Rava Upma",
            "Aloo Paratha",
            "Dosa",
            "Masala Dosa",
            "Millet Khichdi",
        ],
    ),
    (
        "lunch",
        11,
        ["Veg Thali", "Millet Khichdi", "Lemon Rice", "Jeera Rice", "Quinoa Salad"],
    ),
    (
        "a snack",
        16,
        [
            "Pani Puri",
            "Bhel Puri",
            "Vada Pav",
            "Dabeli",
            "Pav Bhaji",
            "Medu Vada",
            "Sprouts Chaat",
            "Fruit Custard",
        ],
    ),
    (
        "dinner",
        19,
        [
            "Hyderabadi Chicken Biryani",
            "Paneer Biryani",
            "Veg Dum Biryani",
            "Paneer Butter Masala",
            "Chilli Paneer",
            "Dal Makhani",
            "Millet Khichdi",
        ],
    ),
    (
        "a late bite",
        23,
        [
            "Gulab Jamun",
            "Rasmalai",
            "Chocolate Brownie",
            "Fruit Custard",
            "Bhel Puri",
            "Medu Vada",
            "Idli Sambar",
        ],
    ),
]


# What people like in this weather, the best first.
WEATHER = {
    "rain": (
        "In this rain",
        [
            "Pav Bhaji",
            "Vada Pav",
            "Medu Vada",
            "Veg Manchurian",
            "Chilli Paneer",
            "Masala Dosa",
            "Paneer Butter Masala",
        ],
    ),
    "hot": (
        "In this heat",
        ["Fruit Custard", "Sprouts Chaat", "Quinoa Salad", "Paneer Tikka Salad", "Lemon Rice"],
    ),
    "mild": (
        "In mild weather",
        [
            "Chole Bhature",
            "Veg Hakka Noodles",
            "Kadai Paneer",
            "Masala Dosa",
            "Lemon Rice",
            "Quinoa Salad",
        ],
    ),
    "cold": (
        "In this cold",
        ["Dal Makhani", "Millet Khichdi", "Chole Bhature", "Paneer Butter Masala", "Idli Sambar"],
    ),
}


class Idea(BaseModel):
    why: str
    dish: str


class Usual(BaseModel):
    name: str
    restaurant_name: str
    times: int


class Ideas(BaseModel):
    meal: str
    weather: Weather | None
    ask_weather: str | None  # without weather: where the browser can ask for it
    dishes: list[Idea]
    usual: Usual | None


def get_ideas(
    session: Session, person: Profile, now: datetime, weather: Weather | None = None
) -> Ideas:
    hour = now.astimezone(INDIA).hour
    # The last meal that has started. Before 5 AM none has, and it is still the late bite.
    meal, _, for_meal = next((one for one in reversed(MEALS) if hour >= one[1]), MEALS[-1])
    why, for_weather = WEATHER.get(weather.feels, ("", [])) if weather else ("", [])

    here = _can_order(session, person)
    fits_meal = [Idea(why=f"For {meal}", dish=dish) for dish in for_meal if dish in here]
    fits_weather = [Idea(why=why, dish=dish) for dish in for_weather if dish in here]
    # One for the time, if possible one that suits the weather too. Then one for the weather.
    fits_meal.sort(key=lambda idea: idea.dish not in for_weather)
    best = fits_meal[:1]
    taken = {idea.dish for idea in best}
    others = [idea for idea in [*fits_weather, *fits_meal[1:]] if idea.dish not in taken]
    return Ideas(
        meal=meal,
        weather=weather,
        ask_weather=None if weather else address_for(person.city),
        dishes=[*best, *others[:1]],
        usual=usual_of(session, person),
    )


def _can_order(session: Session, person: Profile) -> set[str]:
    """Names without the size, so "Pani Puri (Large)" counts as "Pani Puri"."""
    here = select(Restaurant, Dish).join(Dish).where(Restaurant.city == person.city)
    return {
        dish.name.split(" (")[0]
        for place, dish in session.execute(here)
        if not why_not_orderable(person, place, [dish])
    }


def usual_of(session: Session, person: Profile) -> Usual | None:
    """The dish in most of this person's orders. The latest one, if two are equal."""
    times = func.count()
    mine = (
        select(Dish, Restaurant, times)
        .join(OrderItem, OrderItem.dish_id == Dish.id)
        .join(Order, Order.id == OrderItem.order_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Order.user_id == person.user_id, Order.cancelled_at.is_(None))
        .group_by(Dish.id, Restaurant.id)
        .order_by(times.desc(), func.max(Order.placed_at).desc())
        .limit(1)
    )
    found = session.execute(mine).first()
    if found is None:
        return None
    dish, place, count = found
    if why_not_orderable(person, place, [dish]):
        return None
    return Usual(name=dish.name, restaurant_name=place.name, times=count)
