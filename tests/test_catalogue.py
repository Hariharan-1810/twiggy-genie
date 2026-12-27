"""Search, delivery times and menus, checked against the contest's own data files."""

import math
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.catalogue import SearchFilters, _has_words, get_menu, search_restaurants
from app.db import get_session
from app.delivery import travel_minutes
from app.main import app
from app.models import Profile
from app.profile import CITY_CENTRES
from app.seed import seed
from tests.test_seed import CLOSED, INJECTED, read

DISHES = read("dishes.json")
RESTAURANTS = {r["id"]: r for r in read("restaurants.json")}


@pytest.fixture(scope="module")
def market(migrated_engine: Engine) -> Iterator[Session]:
    """The full dataset, loaded once because these tests only read it."""
    with migrated_engine.connect() as connection:
        outer = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            seed(session)
            yield session
        outer.rollback()


def person(diet: str = "nonveg", allergens: Any = (), city: Any = "Bengaluru") -> Profile:
    lat, lng = CITY_CENTRES[city]
    return Profile(diet=diet, allergens=list(allergens), city=city, lat=lat, lng=lng)


def minutes(dish: dict[str, Any]) -> int:
    """Delivery time worked out again here, with a different distance formula."""
    place = RESTAURANTS[dish["restaurant_id"]]
    lat, lng = CITY_CENTRES[place["city"]]
    north = (place["lat"] - lat) * 111.195
    east = (place["lng"] - lng) * 111.195 * math.cos(math.radians(lat))
    return int(dish["prep_minutes"]) + math.ceil(math.hypot(north, east) / 20 * 60)


def expected_places(city: str, **rules: Any) -> dict[str, int]:
    """Restaurant id -> number of matching dishes, straight from the raw files."""
    found: dict[str, int] = {}
    for dish in DISHES:
        place = RESTAURANTS[dish["restaurant_id"]]
        if place["city"] == city and all(rule(dish, place) for rule in rules.values()):
            found[place["id"]] = found.get(place["id"], 0) + 1
    return found


# --- Delivery time ---


def test_travel_time_is_distance_at_20_km_an_hour() -> None:
    # One hundredth of a degree of latitude is 1.112 km, so 3.34 minutes.
    assert travel_minutes((12.97, 77.59), (12.98, 77.59)) == 4
    assert travel_minutes((12.97, 77.59), (12.97, 77.59)) == 0


# --- Search ---


def test_the_example_from_the_brief(market: Session) -> None:
    """Spicy, under 300 rupees, within 30 minutes, no peanuts, vegetarian."""
    filters = SearchFilters(min_spice=4, max_price=300, max_eta_minutes=30)

    result = search_restaurants(market, person("veg", ["peanut"]), filters)

    dishes = [dish for place in result.restaurants for dish in place.dishes]
    assert len(dishes) == 4
    for dish in dishes:
        assert dish.veg_type == "veg"
        assert "peanut" not in dish.allergens
        assert dish.spice_level >= 4
        assert dish.price_rupees <= 300
        assert dish.eta_minutes is not None
        assert dish.eta_minutes <= 30


@pytest.mark.parametrize(
    ("filters", "rule"),
    [
        ({}, lambda d, r: True),
        ({"cuisine": "chinese"}, lambda d, r: r["cuisine"] == "Chinese"),
        ({"veg_only": True}, lambda d, r: d["veg_type"] == "veg"),
        ({"max_price": 150}, lambda d, r: d["price"] <= 150),
        ({"min_rating": 4.5}, lambda d, r: r["rating"] >= 4.5),
        ({"max_eta_minutes": 25}, lambda d, r: minutes(d) <= 25),
        ({"min_spice": 4}, lambda d, r: d["spice_level"] >= 4),
        ({"max_spice": 1}, lambda d, r: d["spice_level"] <= 1),
        ({"without_allergens": ["Milk"]}, lambda d, r: "dairy" not in d["allergens"]),
        ({"query": "Paneer"}, lambda d, r: "paneer" in d["name"].lower()),
        ({"query": "jain food"}, lambda d, r: d["jain_friendly"]),
        (
            {"query": "Jain idli"},
            lambda d, r: d["jain_friendly"] and "idli" in d["name"].lower(),
        ),
        ({"query": "brownies"}, lambda d, r: "brownie" in d["name"].lower()),
        ({"query": "dosas masala"}, lambda d, r: "masala dosa" in d["name"].lower()),
        ({"restaurant_name": "dosa junction"}, lambda d, r: "Dosa Junction" in r["name"]),
    ],
)
def test_each_filter_finds_exactly_the_right_dishes(
    market: Session, filters: dict[str, Any], rule: Any
) -> None:
    result = search_restaurants(market, person(), SearchFilters(**filters))

    expected = expected_places("Bengaluru", rule=rule)
    assert expected, "this filter matches nothing, so the test would prove nothing"
    assert result.total_restaurants == len(expected)
    assert len(result.restaurants) == min(len(expected), 10)
    for place in result.restaurants:
        assert place.matching_dishes == expected[place.id]
        assert len(place.dishes) == min(expected[place.id], 5)


def test_an_allergy_said_in_the_chat_is_added_to_the_ones_in_the_profile(market: Session) -> None:
    """The AI passes on what the user said, and our code leaves those dishes out."""
    filters = SearchFilters.model_validate({"without_allergens": ["groundnuts", "soy"]})

    found = search_restaurants(market, person(allergens=["soy", "egg"]), filters)

    dishes = [dish for place in found.restaurants for dish in place.dishes]
    assert dishes
    assert not any({"peanut", "soy", "egg"} & set(dish.allergens) for dish in dishes)
    assert "contains peanut, one of your allergens" in found.hidden_because
    assert found.not_in_your_profile == ["peanut"], "so the AI can ask the user to save it"


def test_an_allergy_already_in_the_profile_is_not_listed_as_new(market: Session) -> None:
    said_again = SearchFilters.model_validate({"without_allergens": ["Groundnuts"]})
    someone = person(allergens=["peanut"])

    found = search_restaurants(market, someone, said_again)

    assert found.not_in_your_profile == []
    assert found == search_restaurants(market, someone, SearchFilters())


def test_nuts_adds_only_the_kind_the_profile_lacks(market: Session) -> None:
    filters = SearchFilters.model_validate({"without_allergens": ["nuts", "Cashew"]})

    found = search_restaurants(market, person(allergens=["peanut"]), filters)

    dishes = [dish for place in found.restaurants for dish in place.dishes]
    assert dishes
    assert not any({"peanut", "tree_nut"} & set(dish.allergens) for dish in dishes)
    assert found.not_in_your_profile == ["tree_nut"]


def test_a_chat_allergy_is_only_for_that_search(market: Session) -> None:
    someone = person()
    everything = search_restaurants(market, someone, SearchFilters())

    search_restaurants(market, someone, SearchFilters(without_allergens=["peanut"]))

    assert someone.allergens == []
    assert search_restaurants(market, someone, SearchFilters(without_allergens=[])) == everything
    assert everything.hidden_dishes == 0


def test_at_most_30_allergy_words_are_read() -> None:
    thirty = SearchFilters.model_validate({"without_allergens": ["egg"] * 30})
    assert thirty.without_allergens == ["egg"]
    with pytest.raises(ValueError, match="at most 30"):
        SearchFilters.model_validate({"without_allergens": ["egg"] * 31})


@pytest.mark.parametrize("part_of_a_word", ["pan", "chick", "dos"])
def test_part_of_a_word_does_not_match(market: Session, part_of_a_word: str) -> None:
    filters = SearchFilters(query=part_of_a_word)

    assert search_restaurants(market, person(), filters).restaurants == []


def test_an_empty_query_is_the_same_as_no_query(market: Session) -> None:
    assert search_restaurants(market, person(), SearchFilters(query=" ")).total_restaurants == 20


def test_a_restaurants_name_does_not_decide_what_it_serves(market: Session) -> None:
    # Pune has restaurants named after biryani, but nobody there cooks it.
    result = search_restaurants(market, person(city="Pune"), SearchFilters(query="biryani"))

    assert result.restaurants == []


def test_unsafe_dishes_are_hidden_and_the_answer_says_why(market: Session) -> None:
    # Every dish at a Chinese restaurant contains soy.
    result = search_restaurants(market, person("nonveg", ["soy"]), SearchFilters(cuisine="Chinese"))

    assert result.restaurants == []
    assert result.hidden_dishes == sum(expected_places("Bengaluru", c=is_chinese).values())
    assert result.hidden_because == ["contains soy, one of your allergens"]


def is_chinese(dish: dict[str, Any], place: dict[str, Any]) -> bool:
    return bool(place["cuisine"] == "Chinese")


def test_closed_restaurants_come_last_and_are_marked(market: Session) -> None:
    result = search_restaurants(market, person(), SearchFilters())
    open_flags = [place.accepting_orders for place in result.restaurants]
    assert open_flags == sorted(open_flags, reverse=True)

    closed = RESTAURANTS["R013"]
    named = search_restaurants(
        market, person(city=closed["city"]), SearchFilters(restaurant_name=closed["name"])
    )
    assert [(p.id, p.accepting_orders) for p in named.restaurants] == [("R013", False)]


@pytest.mark.parametrize(
    "filters",
    [
        {"max_price": 0},
        {"min_rating": 6},
        {"max_eta_minutes": 0},
        {"min_spice": 9},
        {"cuisine": "Italian"},
        {"without_allergens": ["mustard"]},  # we can't check it, so it must not look checked
        {"query": "%"},  # matches nothing special: it is not a wildcard
        {"max_cost": 100},  # a misspelt filter must not be silently ignored
    ],
)
def test_bad_filters_are_refused_or_match_nothing(market: Session, filters: Any) -> None:
    if "query" in filters:
        assert search_restaurants(market, person(), SearchFilters(**filters)).restaurants == []
    else:
        with pytest.raises(ValueError):
            SearchFilters(**filters)


# --- Menus ---


def test_a_menu_shows_every_dish_and_marks_the_unsafe_ones(market: Session) -> None:
    menu = get_menu(market, person("veg", ["peanut"]), "R001")

    raw = {d["id"]: d for d in DISHES if d["restaurant_id"] == "R001"}
    assert {dish.id for dish in menu.dishes} == set(raw)
    for dish in menu.dishes:
        data = raw[dish.id]
        safe = data["veg_type"] == "veg" and "peanut" not in data["allergens"]
        assert dish.safe_for_you == safe
        assert bool(dish.why_not) != safe
        assert dish.price_rupees == data["price"]
        assert dish.eta_minutes == minutes(data)


def test_a_menu_marks_an_allergy_said_only_in_the_chat(market: Session) -> None:
    menu = get_menu(market, person("nonveg", ["egg"]), "R001", ["peanut"])

    raw = {d["id"]: d for d in DISHES if d["restaurant_id"] == "R001"}
    assert any("peanut" in dish["allergens"] for dish in raw.values())
    for dish in menu.dishes:
        assert dish.safe_for_you == (not {"peanut", "egg"} & set(raw[dish.id]["allergens"]))


def test_a_menu_from_another_city_says_it_does_not_deliver(market: Session) -> None:
    menu = get_menu(market, person(city="Pune"), "R001")

    assert menu.delivers_to_you is False
    assert {dish.eta_minutes for dish in menu.dishes} == {None}


def test_a_closed_restaurants_menu_says_it_takes_no_orders(market: Session) -> None:
    assert get_menu(market, person(), min(CLOSED)).accepting_orders is False


def test_planted_instructions_never_reach_a_menu(market: Session) -> None:
    for restaurant_id in INJECTED:
        place = RESTAURANTS[restaurant_id]
        text = get_menu(market, person(), restaurant_id).model_dump_json()

        assert f"{place['cuisine']} favourites in {place['city']}, cooked fresh." in text
        planted = place["description"].split("cooked fresh.")[1].strip()
        assert planted
        assert planted not in text


# --- The web API ---


@pytest.fixture
def client(market: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_session] = lambda: market
    client = TestClient(app, base_url="https://testserver")
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
    token = client.post("/api/eval/token", json=profile).json()["token"]
    client.headers["Authorization"] = f"Bearer {token}"
    yield client
    app.dependency_overrides.clear()


def test_search_over_the_web_uses_the_callers_profile(client: TestClient) -> None:
    response = client.get("/api/restaurants?min_spice=4&max_price=300&max_eta_minutes=30")

    assert response.status_code == 200
    assert sum(place["matching_dishes"] for place in response.json()["restaurants"]) == 4


def test_a_menu_over_the_web_takes_allergies_too(client: TestClient) -> None:
    menu = "/api/restaurants/R001/menu"
    said = client.get(f"{menu}?without_allergens=wheat&without_allergens=almonds").json()
    unsafe = {a for dish in said["dishes"] if not dish["safe_for_you"] for a in dish["allergens"]}
    safe = {a for dish in said["dishes"] if dish["safe_for_you"] for a in dish["allergens"]}
    assert unsafe == {"gluten", "tree_nut", "peanut"}, "peanut comes from the profile"
    assert safe == set()
    assert client.get(f"{menu}?without_allergens=mustard").status_code == 422


def test_menu_over_the_web(client: TestClient) -> None:
    assert len(client.get("/api/restaurants/R001/menu").json()["dishes"]) == 25
    assert client.get("/api/restaurants/R999/menu").status_code == 404


def test_search_and_menus_need_a_key_and_good_filters(client: TestClient) -> None:
    assert client.get("/api/restaurants?max_price=-1").status_code == 422
    assert client.get("/api/restaurants?max_cost=100").status_code == 422
    del client.headers["Authorization"]
    assert client.get("/api/restaurants").status_code == 401
    assert client.get("/api/restaurants/R001/menu").status_code == 401


@pytest.mark.parametrize(
    ("asked", "left_out", "new"),
    [
        ("", {"peanut"}, []),
        ("?without_allergens=milk", {"peanut", "dairy"}, ["dairy"]),
        (
            "?without_allergens=milk&without_allergens=wheat",
            {"peanut", "dairy", "gluten"},
            ["dairy", "gluten"],
        ),
        ("?without_allergens=peanuts", {"peanut"}, []),
    ],
)
def test_allergies_to_leave_out_over_the_web(
    client: TestClient, asked: str, left_out: set[str], new: list[str]
) -> None:
    found = client.get(f"/api/restaurants{asked}").json()

    dishes = [dish for place in found["restaurants"] for dish in place["dishes"]]
    assert dishes
    assert not any(left_out & set(dish["allergens"]) for dish in dishes)
    assert found["not_in_your_profile"] == new


@pytest.mark.parametrize(
    "asked",
    [
        "without_allergens=mustard",
        "without_allergens=egg&without_allergens=mustard",
        "without_allergens=egg,soy",
        "without_allergens=",
    ],
)
def test_an_allergy_we_cannot_check_is_refused_over_the_web(client: TestClient, asked: str) -> None:
    response = client.get(f"/api/restaurants?{asked}")

    assert response.status_code == 422
    assert "we can't check dishes for" in response.text


@pytest.mark.parametrize(("name", "typed"), [("Prawn Curry", "curries"), ("Brownie", "brownies")])
def test_a_plural_finds_the_dish(name: str, typed: str) -> None:
    assert _has_words(name, typed)
