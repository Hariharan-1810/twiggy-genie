"""An idea is only worth showing if the person can really order it now."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app import ideas
from app.cart import add_to_cart
from app.db import get_session
from app.ideas import get_ideas
from app.main import app
from app.orders import cancel_order, place_order, preview_order
from app.profile import CITY_CENTRES
from app.weather import Weather
from tests.shop import make_person, open_market
from tests.test_models import add, make_dish
from tests.test_seed import read


def at(hour: int, minute: int = 0) -> datetime:
    """This time in India, as the server's clock gives it."""
    return datetime(2026, 12, 26, hour, minute, tzinfo=ideas.INDIA).astimezone(UTC)


def order(db: Session, person: Any, dish: str, quantity: int = 1) -> str:
    add_to_cart(db, person, dish, quantity)
    placed = place_order(db, person, preview_order(db, person).confirmation_id).order
    assert placed is not None
    return str(placed.order_id)


@pytest.mark.parametrize(
    ("hour", "meal", "dish"),
    [
        (5, "breakfast", "Idli"),
        (10, "breakfast", "Idli"),
        (11, "lunch", "Veg Thali"),
        (16, "a snack", "Pani Puri"),
        (19, "dinner", "Paneer Biryani"),
        (23, "a late bite", "Gulab Jamun"),
        (2, "a late bite", "Gulab Jamun"),
    ],
)
def test_the_idea_fits_the_time_in_india(db: Session, hour: int, meal: str, dish: str) -> None:
    open_market(db)
    for name in ("Veg Thali", "Pani Puri (Large)", "Paneer Biryani", "Gulab Jamun"):
        add(db, make_dish(id=name[:8], name=name))

    found = get_ideas(db, make_person(db), at(hour))

    assert (found.meal, found.dishes[0].why) == (meal, f"For {meal}")
    assert found.dishes[0].dish == dish


def test_an_unsafe_closed_or_faraway_dish_is_never_an_idea(db: Session) -> None:
    open_market(db)
    add(db, make_dish(id="A", name="Pani Puri", allergens=["peanut"]))
    add(db, make_dish(id="B", name="Bhel Puri", veg_type="nonveg"))
    add(db, make_dish(id="C", name="Vada Pav", restaurant_id="R003"))  # closed
    add(db, make_dish(id="D", name="Dabeli", restaurant_id="R004"))  # in Pune
    add(db, make_dish(id="E", name="Pav Bhaji"))

    assert [idea.dish for idea in get_ideas(db, make_person(db), at(17)).dishes] == ["Pav Bhaji"]


def test_nothing_fits_the_time_so_there_is_no_idea(db: Session) -> None:
    open_market(db)
    assert get_ideas(db, make_person(db), at(13)).dishes == []


def outside(feels: str) -> Weather:
    return Weather.model_validate({"degrees": 25, "sky": "cloudy", "feels": feels})


@pytest.mark.parametrize(
    ("feels", "expected"),
    [
        # Dal Makhani is for dinner and for the cold, so it goes first.
        ("cold", [("For dinner", "Dal Makhani"), ("In this cold", "Chole Bhature")]),
        ("rain", [("For dinner", "Paneer Biryani"), ("In this rain", "Pav Bhaji")]),
        ("hot", [("For dinner", "Paneer Biryani"), ("In this heat", "Fruit Custard")]),
        ("mild", [("For dinner", "Paneer Biryani"), ("In mild weather", "Chole Bhature")]),
        (None, [("For dinner", "Paneer Biryani"), ("For dinner", "Dal Makhani")]),
    ],
)
def test_the_time_and_the_weather_work_together(
    db: Session, feels: str | None, expected: list[tuple[str, str]]
) -> None:
    open_market(db)
    for number, name in enumerate(
        ["Paneer Biryani", "Dal Makhani", "Chole Bhature", "Pav Bhaji", "Fruit Custard"]
    ):
        add(db, make_dish(id=f"W{number}", name=name))

    found = get_ideas(db, make_person(db), at(20), outside(feels) if feels else None)

    assert [(idea.why, idea.dish) for idea in found.dishes] == expected


def test_the_weather_never_brings_an_unsafe_dish(db: Session) -> None:
    open_market(db)
    add(db, make_dish(id="A", name="Pav Bhaji", allergens=["peanut"]))
    assert get_ideas(db, make_person(db), at(13), outside("rain")).dishes == []


def test_the_usual_is_what_you_order_most(db: Session) -> None:
    open_market(db)
    person = make_person(db)
    assert get_ideas(db, person, at(9)).usual is None

    order(db, person, "PIZZA")
    usual = get_ideas(db, person, at(9)).usual
    assert usual is not None
    assert (usual.name, usual.restaurant_name, usual.times) == ("Pizza", "Royal Point", 1)

    for _ in range(2):
        order(db, person, "DOSA", 3)
    order(db, make_person(db), "IDLI")  # someone else's
    cancel_order(db, person, order(db, person, "PIZZA"))

    usual = get_ideas(db, person, at(9)).usual
    assert usual is not None
    assert (usual.name, usual.times) == ("Dosa", 2)


def test_the_usual_is_left_out_when_it_cannot_be_ordered_any_more(db: Session) -> None:
    open_market(db)
    person = make_person(db, allergens=[])
    order(db, person, "SATAY")
    person.allergens = ["peanut"]
    db.flush()

    assert get_ideas(db, person, at(9)).usual is None


@pytest.mark.parametrize("fits", [lambda d: d["veg_type"] == "veg", lambda d: d["jain_friendly"]])
def test_the_real_dataset_has_an_idea_for_every_city_and_time(fits: Any) -> None:
    """Counted from the contest's files, for a vegetarian and for the strictest diet."""
    open_places = {r["id"]: r["city"] for r in read("restaurants.json") if r["is_open"]}
    for city in CITY_CENTRES:
        names = {
            d["name"].split(" (")[0]
            for d in read("dishes.json")
            if open_places.get(d["restaurant_id"]) == city and fits(d)
        }
        wanted = {meal: dishes for meal, _, dishes in ideas.MEALS} | dict(ideas.WEATHER.values())
        for why, dishes in wanted.items():
            assert names & set(dishes), f"nothing for {why} in {city}"


def test_ideas_over_the_web(db: Session) -> None:
    open_market(db)
    app.dependency_overrides[get_session] = lambda: db
    client = TestClient(app, base_url="https://testserver")
    try:
        assert client.get("/api/ideas").status_code == 401
        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
        client.post("/api/guest", json=profile)
        found = client.get("/api/ideas").json()
        assert found["meal"] in {meal for meal, _, _ in ideas.MEALS}
        assert found["usual"] is None
        assert found["weather"] is None, "the tests are offline, and the ideas still work"
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def visitor(db: Session) -> Iterator[TestClient]:
    """A vegetarian guest in Bengaluru, while the weather service refuses our server."""
    open_market(db)
    app.dependency_overrides[get_session] = lambda: db
    client = TestClient(app, base_url="https://testserver")
    client.post("/api/guest", json={"diet": "veg", "allergens": [], "city": "Bengaluru"})
    yield client
    app.dependency_overrides.clear()


RAIN = {
    "temperature_2m": 21.4,
    "apparent_temperature": 22.0,
    "precipitation": 0.3,
    "weather_code": 61,
}


def test_when_our_server_is_refused_the_browser_can_ask_for_the_weather(
    visitor: TestClient,
) -> None:
    ask = httpx2.URL(visitor.get("/api/ideas").json()["ask_weather"])
    assert ask.host == "api.open-meteo.com"
    assert set(ask.params) == {"latitude", "longitude", "current"}, "nothing about the user"

    # Open-Meteo's answer also has the time in it, which we don't need.
    seen = visitor.get("/api/ideas", params=RAIN | {"time": "2026-12-27T11:00"}).json()
    assert seen["weather"] == {"degrees": 21, "sky": "raining", "feels": "rain"}
    assert seen["ask_weather"] is None


def test_the_weather_from_one_browser_is_never_shown_to_others(visitor: TestClient) -> None:
    visitor.get("/api/ideas", params=RAIN)
    assert visitor.get("/api/ideas").json()["weather"] is None


@pytest.mark.parametrize(
    "wrong", [{"weather_code": "nan"}, {"temperature_2m": "inf"}, {"temperature_2m": 9999}]
)
def test_nonsense_from_a_browser_is_refused(visitor: TestClient, wrong: dict[str, Any]) -> None:
    assert visitor.get("/api/ideas", params=RAIN | wrong).status_code == 422


def test_half_an_answer_from_a_browser_counts_as_no_weather(visitor: TestClient) -> None:
    found = visitor.get("/api/ideas", params={"weather_code": 61})
    assert (found.status_code, found.json()["weather"]) == (200, None)


def test_our_pages_may_ask_the_weather_service_and_no_other_site(visitor: TestClient) -> None:
    rules = visitor.get("/healthz").headers["content-security-policy"].split("; ")
    assert "connect-src 'self' https://api.open-meteo.com" in rules
    assert "default-src 'self'" in rules
