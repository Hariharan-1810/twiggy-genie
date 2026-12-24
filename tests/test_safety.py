"""The one rule that decides whether a dish is safe for a person."""

import pytest

from app.safety import why_not_safe
from tests.test_models import make_dish


@pytest.mark.parametrize(
    ("diet", "allowed"),
    [
        ("veg", {"plain veg", "jain"}),
        ("jain", {"jain"}),
        ("eggetarian", {"plain veg", "jain", "egg"}),
        ("nonveg", {"plain veg", "jain", "egg", "meat"}),
    ],
)
def test_each_diet_allows_only_its_own_food(diet: str, allowed: set[str]) -> None:
    dishes = {
        "plain veg": make_dish(veg_type="veg", jain_friendly=False),
        "jain": make_dish(veg_type="veg", jain_friendly=True),
        "egg": make_dish(veg_type="egg"),
        "meat": make_dish(veg_type="nonveg"),
    }

    assert {name for name, dish in dishes.items() if not why_not_safe(dish, diet, [])} == allowed


def test_a_dish_with_the_users_allergen_is_unsafe_and_says_why() -> None:
    dish = make_dish(allergens=["dairy", "peanut"])

    assert why_not_safe(dish, "veg", ["peanut", "soy"]) == [
        "contains peanut, one of your allergens"
    ]
    assert why_not_safe(dish, "veg", ["soy"]) == []


def test_every_reason_is_given() -> None:
    dish = make_dish(veg_type="egg", allergens=["egg", "tree_nut"])

    assert why_not_safe(dish, "veg", ["egg", "tree_nut"]) == [
        "contains egg, one of your allergens",
        "contains tree nut, one of your allergens",
        "is not vegetarian",
    ]


def test_an_unknown_diet_stops_instead_of_allowing_everything() -> None:
    with pytest.raises(KeyError):
        why_not_safe(make_dish(), "vegan", [])
