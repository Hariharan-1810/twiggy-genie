"""What people type into a profile, and what we refuse."""

from typing import Any, get_args

import pytest
from pydantic import ValidationError

from app.models import Allergen
from app.profile import CITY_CENTRES, EvalProfile, ProfileInput


def make(**changes: Any) -> ProfileInput:
    values: dict[str, Any] = {
        "diet": "veg",
        "allergens": [],
        "city": "Bengaluru",
        "address": "12 MG Road",
        "budget": 500,
    }
    return ProfileInput.model_validate(values | changes)


@pytest.mark.parametrize("allergen", get_args(Allergen))
def test_every_dataset_allergen_is_accepted_as_it_is(allergen: str) -> None:
    assert make(allergens=[allergen]).allergens == [allergen]


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("Peanuts", ["peanut"]),
        (" groundnut ", ["peanut"]),
        ("Ground Nuts", ["peanut"]),
        ("moongphali", ["peanut"]),
        ("tree nuts", ["tree_nut"]),
        ("Tree-Nut", ["tree_nut"]),
        ("cashew", ["tree_nut"]),
        ("milk", ["dairy"]),
        ("wheat", ["gluten"]),
        ("prawns", ["shellfish"]),
        ("soya", ["soy"]),
        ("Eggs", ["egg"]),
        # "Nuts" could mean either, so we protect against both.
        ("nuts", ["peanut", "tree_nut"]),
    ],
)
def test_everyday_allergen_words_are_understood(typed: str, stored: list[str]) -> None:
    assert make(allergens=[typed]).allergens == stored


def test_the_same_allergen_twice_is_stored_once() -> None:
    assert make(allergens=["peanut", "Groundnuts", "egg"]).allergens == ["egg", "peanut"]


@pytest.mark.parametrize("unknown", ["mustard", "", "fish", 5, None, ["peanut"]])
def test_an_allergen_we_cannot_check_is_refused(unknown: Any) -> None:
    with pytest.raises(ValidationError, match="can't check"):
        make(allergens=["peanut", unknown])


def test_a_very_long_allergen_list_is_refused() -> None:
    with pytest.raises(ValidationError, match="at most 30"):
        make(allergens=["peanut"] * 31)


@pytest.mark.parametrize("not_a_list", ["peanut", None, {"peanut": True}])
def test_allergens_must_be_a_list(not_a_list: Any) -> None:
    with pytest.raises(ValidationError):
        make(allergens=not_a_list)


@pytest.mark.parametrize("model", [ProfileInput, EvalProfile])
def test_leaving_allergens_out_is_not_the_same_as_having_none(model: Any) -> None:
    values = {"diet": "veg", "city": "Pune", "address": "12 MG Road", "budget": 500}
    with pytest.raises(ValidationError) as error:
        model.model_validate(values)
    assert [e["loc"] for e in error.value.errors()] == [("allergens",)]


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("veg", "veg"),
        ("Vegetarian", "veg"),
        ("JAIN", "jain"),
        ("eggetarian", "eggetarian"),
        ("nonveg", "nonveg"),
        ("Non-Veg", "nonveg"),
        ("non vegetarian", "nonveg"),
    ],
)
def test_diets(typed: str, stored: str) -> None:
    assert make(diet=typed).diet == stored


@pytest.mark.parametrize("diet", ["vegan", "", None, 1, ["veg"]])
def test_a_diet_we_cannot_check_is_refused(diet: Any) -> None:
    with pytest.raises(ValidationError):
        make(diet=diet)


@pytest.mark.parametrize(
    ("typed", "stored"),
    [("bengaluru", "Bengaluru"), (" Bangalore ", "Bengaluru"), ("New Delhi", "Delhi")],
)
def test_cities(typed: str, stored: str) -> None:
    assert make(city=typed).city == stored


@pytest.mark.parametrize("city", ["Kolkata", "", None, 5])
def test_a_city_we_do_not_deliver_in_is_refused(city: Any) -> None:
    with pytest.raises(ValidationError):
        make(city=city)


@pytest.mark.parametrize("budget", [0, -1, 1_000_001, 99.5, "lots", None])
def test_impossible_budgets_are_refused(budget: Any) -> None:
    with pytest.raises(ValidationError):
        make(budget=budget)


def test_an_address_is_tidied_into_one_line() -> None:
    assert make(address="  12 MG Road\n  Bengaluru ").address == "12 MG Road Bengaluru"


@pytest.mark.parametrize("address", ["", "   ", "x" * 301, "12 MG\x00Road", "12 MG \ud800"])
def test_addresses_the_database_cannot_use_are_refused(address: str) -> None:
    with pytest.raises(ValidationError):
        make(address=address)


def test_a_test_profile_needs_no_address_and_gets_a_normal_budget() -> None:
    profile = EvalProfile.model_validate({"diet": "jain", "allergens": [], "city": "Pune"})

    assert profile.budget == 500
    assert profile.address == "City centre, Pune"


def test_every_city_has_a_centre_inside_its_delivery_area() -> None:
    assert set(CITY_CENTRES) == {
        "Bengaluru",
        "Mumbai",
        "Delhi",
        "Hyderabad",
        "Chennai",
        "Pune",
    }
    for lat, lng in CITY_CENTRES.values():
        assert 12 < lat < 29
        assert 72 < lng < 81
