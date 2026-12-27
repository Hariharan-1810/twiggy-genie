"""Search restaurants and read menus, always for one person."""

import re
from collections.abc import Sequence
from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import find
from app.delivery import travel_minutes
from app.errors import NotFound
from app.models import Allergen, Dish, Profile, Restaurant
from app.profile import translate_allergens, translate_with
from app.safety import why_not_safe

Cuisine = Literal[
    "Biryani",
    "Chinese",
    "Desserts",
    "Healthy",
    "North Indian",
    "Seafood",
    "South Indian",
    "Street Food",
]

# Short answers, so an AI assistant isn't flooded. The totals say how many there were.
MAX_RESTAURANTS = 10
MAX_DISHES_EACH = 5


# The search filters. The website and the MCP tool both use these, so the rules and
# labels are the same.
Query = Annotated[
    str | None,
    Field(
        max_length=100,
        description="Words in the dish name, like 'paneer biryani'. 'jain' finds Jain-friendly "
        "dishes. Not for a cuisine, dessert, spice or a restaurant: use those filters",
    ),
]
CuisineFilter = Annotated[
    Cuisine | None,
    translate_with({name.lower(): name for name in get_args(Cuisine)}),
    Field(description="The kind of food the restaurant cooks"),
]
RestaurantName = Annotated[
    str | None,
    Field(
        max_length=100,
        description="Only when the user names a restaurant. Names don't tell what it cooks",
    ),
]
VegOnly = Annotated[bool, Field(description="Only vegetarian dishes, for this search")]
MaxPrice = Annotated[
    int | None, Field(ge=1, le=1_000_000, description="Highest price of one dish, in rupees")
]
MinRating = Annotated[float | None, Field(ge=0, le=5, description="Lowest restaurant rating")]
MaxEta = Annotated[int | None, Field(ge=1, description="Longest delivery time")]
MinSpice = Annotated[int | None, Field(ge=1, le=5, description="1 is mild. Spicy means 4 or more")]
MaxSpice = Annotated[int | None, Field(ge=1, le=5, description="Mild means 2 or less")]

WithoutAllergens = Annotated[
    list[Allergen],
    BeforeValidator(translate_allergens),
    Field(
        description="Allergies the user mentions in the chat. Those in their profile are always "
        "checked. Give these again in every search and menu"
    ),
]


class SearchFilters(BaseModel):
    """Every filter is optional. A dish must pass all the ones given."""

    # A misspelt filter is refused. Ignoring it would return dishes the user ruled out.
    model_config = ConfigDict(extra="forbid")

    query: Query = None
    cuisine: CuisineFilter = None
    restaurant_name: RestaurantName = None
    veg_only: VegOnly = False
    max_price: MaxPrice = None
    min_rating: MinRating = None
    max_eta_minutes: MaxEta = None
    min_spice: MinSpice = None
    max_spice: MaxSpice = None
    without_allergens: WithoutAllergens = []


class DishOut(BaseModel):
    id: str
    name: str
    price_rupees: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int | None = Field(description="Cooking plus travel. Empty if they don't deliver")


class MenuDish(DishOut):
    safe_for_you: bool
    why_not: list[str]


class RestaurantOut(BaseModel):
    id: str
    name: str
    cuisine: str
    rating: float
    accepting_orders: bool


class RestaurantMatch(RestaurantOut):
    matching_dishes: int
    dishes: list[DishOut] = Field(description="The best rated matches. get_menu shows all dishes")


class SearchResult(BaseModel):
    restaurants: list[RestaurantMatch]
    total_restaurants: int
    hidden_dishes: int = Field(description="Matches left out because they aren't safe for the user")
    hidden_because: list[str]
    not_in_your_profile: list[Allergen] = Field(
        description="Allergies given for this search only. The cart doesn't check them. Ask the "
        "user to add them to their profile"
    )


class Menu(RestaurantOut):
    city: str
    description: str
    usual_hours: str = Field(description="Information only. accepting_orders decides")
    delivers_to_you: bool
    dishes: list[MenuDish]


def search_restaurants(session: Session, person: Profile, filters: SearchFilters) -> SearchResult:
    """Restaurants in the person's city with safe dishes that pass every filter."""
    wanted = select(Restaurant, Dish).join(Dish).where(Restaurant.city == person.city)
    if filters.cuisine:
        wanted = wanted.where(Restaurant.cuisine == filters.cuisine)
    if filters.min_rating is not None:
        wanted = wanted.where(Restaurant.rating >= filters.min_rating)
    if filters.veg_only:
        wanted = wanted.where(Dish.veg_type == "veg")
    if filters.max_price is not None:
        wanted = wanted.where(Dish.price_rupees <= filters.max_price)
    if filters.min_spice is not None:
        wanted = wanted.where(Dish.spice_level >= filters.min_spice)
    if filters.max_spice is not None:
        wanted = wanted.where(Dish.spice_level <= filters.max_spice)

    only_said = [a for a in filters.without_allergens if a not in person.allergens]
    places: dict[str, Restaurant] = {}
    safe: dict[str, list[DishOut]] = {}
    hidden = 0
    reasons: set[str] = set()
    for place, dish in session.execute(wanted.order_by(Dish.rating.desc(), Dish.id)):
        eta = _eta(person, place, dish)
        if (
            not _has_words(_searched_words(dish), filters.query)
            or not _has_words(place.name, filters.restaurant_name)
            or (filters.max_eta_minutes and (eta is None or eta > filters.max_eta_minutes))
        ):
            continue
        problems = why_not_safe(dish, person.diet, [*person.allergens, *only_said])
        if problems:
            hidden += 1
            reasons.update(problems)
            continue
        places[place.id] = place
        safe.setdefault(place.id, []).append(DishOut(**_dish_fields(dish, eta)))

    # Open places first, then the best rated.
    ordered = sorted(places.values(), key=lambda p: (not p.is_open, -p.rating, p.id))
    return SearchResult(
        restaurants=[
            RestaurantMatch(
                **_restaurant_fields(place),
                matching_dishes=len(safe[place.id]),
                dishes=safe[place.id][:MAX_DISHES_EACH],
            )
            for place in ordered[:MAX_RESTAURANTS]
        ],
        total_restaurants=len(ordered),
        hidden_dishes=hidden,
        hidden_because=sorted(reasons),
        not_in_your_profile=only_said,
    )


def get_menu(
    session: Session,
    person: Profile,
    restaurant_id: str,
    without_allergens: Sequence[Allergen] = (),
) -> Menu:
    """The whole menu. Unsafe dishes stay visible, marked with the reason."""
    place = find(session, Restaurant, restaurant_id)
    if place is None:
        raise NotFound(f"There is no restaurant {restaurant_id[:40]!r}.")
    dishes = session.scalars(select(Dish).where(Dish.restaurant_id == place.id).order_by(Dish.id))
    only_said = [a for a in without_allergens if a not in person.allergens]
    menu = []
    for dish in dishes:
        problems = why_not_safe(dish, person.diet, [*person.allergens, *only_said])
        fields = _dish_fields(dish, _eta(person, place, dish))
        menu.append(MenuDish(**fields, safe_for_you=not problems, why_not=problems))
    return Menu(
        **_restaurant_fields(place),
        city=place.city,
        description=place.description,
        usual_hours=place.open_hours,
        delivers_to_you=place.city == person.city,
        dishes=menu,
    )


def _eta(person: Profile, place: Restaurant, dish: Dish) -> int | None:
    if place.city != person.city:
        return None
    return dish.prep_minutes + travel_minutes((place.lat, place.lng), (person.lat, person.lng))


def _searched_words(dish: Dish) -> str:
    """The name, and what people also type: no dish has "jain" in its name, but many are."""
    return f"{dish.name} food{' jain' if dish.jain_friendly else ''}"


def _has_words(name: str, typed: str | None) -> bool:
    """Is every typed word in the name? 'Dosas' also finds 'Dosa'."""
    if not typed or not typed.strip():
        return True
    wanted = _words(typed)
    return bool(wanted) and wanted <= _words(name)


def _words(text: str) -> set[str]:
    """Without the plural, so "curries" and "curry" are the same word."""
    singular = (word.removesuffix("s") for word in re.findall(r"\w+", text.lower()))
    return {f"{word[:-2]}y" if word.endswith("ie") else word for word in singular}


def _dish_fields(dish: Dish, eta: int | None) -> dict[str, Any]:
    return {
        "id": dish.id,
        "name": dish.name,
        "price_rupees": dish.price_rupees,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": dish.allergens,
        "rating": dish.rating,
        "eta_minutes": eta,
    }


def _restaurant_fields(place: Restaurant) -> dict[str, Any]:
    return {
        "id": place.id,
        "name": place.name,
        "cuisine": place.cuisine,
        "rating": place.rating,
        "accepting_orders": place.is_open,
    }
