"""Is this dish safe for this person?

Search, menus, the cart and orders all ask here, so there is only one answer.
It uses the dataset's own allergen and diet fields, never a dish's name.
"""

from app.models import Dish


def why_not_safe(dish: Dish, diet: str, allergens: list[str]) -> list[str]:
    """Every reason this person can't have the dish. An empty list means it is safe."""
    reasons = [
        f"contains {allergen.replace('_', ' ')}, one of your allergens"
        for allergen in dish.allergens
        if allergen in allergens
    ]
    fits, problem = {
        "veg": (dish.veg_type == "veg", "is not vegetarian"),
        "jain": (dish.jain_friendly, "is not Jain-friendly"),
        "eggetarian": (dish.veg_type in ("veg", "egg"), "contains meat or fish"),
        "nonveg": (True, ""),
    }[diet]  # an unknown diet stops here with an error, instead of allowing everything
    return reasons if fits else [*reasons, problem]
