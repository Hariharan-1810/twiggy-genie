"""What a user tells us about themselves: diet, allergens, city, address and budget.

People type "Groundnuts" or "Non-Veg", while the dataset says "peanut" and "nonveg".
We translate the words we know and refuse the rest. Ignoring an unknown allergen
would look like it was understood, and that isn't safe.
"""

import re
import unicodedata
from typing import Annotated, Any, Literal, get_args

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field

from app.models import Allergen, Diet

City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]

# We don't turn addresses into map points, so travel time is measured from here.
CITY_CENTRES: dict[City, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}

DEFAULT_BUDGET = 500

_CITY_WORDS = {city.lower(): city for city in get_args(City)} | {
    "bangalore": "Bengaluru",
    "bombay": "Mumbai",
    "new delhi": "Delhi",
    "madras": "Chennai",
}

_DIET_WORDS = {
    "veg": "veg",
    "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "nonveg": "nonveg",
    "non veg": "nonveg",
    "non vegetarian": "nonveg",
}

_WORDS_FOR_ALLERGEN: dict[Allergen, list[str]] = {
    "dairy": ["dairy", "milk", "lactose"],
    "egg": ["egg", "eggs"],
    "gluten": ["gluten", "wheat"],
    # A plain "nuts" could mean either kind, so it is listed under both.
    "peanut": [
        *["peanut", "peanuts", "groundnut", "groundnuts", "ground nut", "ground nuts"],
        *["moongphali", "mungfali", "nut", "nuts"],
    ],
    "shellfish": ["shellfish", "prawn", "prawns", "shrimp", "crab", "lobster"],
    "soy": ["soy", "soya", "soybean", "soybeans"],
    "tree_nut": [
        *["tree nut", "tree nuts", "nut", "nuts", "almond", "almonds", "cashew", "cashews"],
        *["walnut", "walnuts", "pistachio", "pistachios"],
    ],
}


def _simplify(word: Any) -> str:
    """'Tree-Nut ' and 'tree_nut' both become 'tree nut'."""
    return re.sub(r"[\s_-]+", " ", word).strip().lower() if isinstance(word, str) else ""


def translate_with(words: dict[str, str]) -> BeforeValidator:
    # An unknown word is passed on unchanged, and the Literal type then refuses it.
    return BeforeValidator(lambda typed: words.get(_simplify(typed), typed))


def translate_allergens(typed: Any) -> Any:
    if not isinstance(typed, list):
        return typed
    if len(typed) > 30:
        raise ValueError("list at most 30 allergens")
    found: set[str] = set()
    for word in typed:
        matches = [name for name, words in _WORDS_FOR_ALLERGEN.items() if _simplify(word) in words]
        if not matches:
            raise ValueError(
                f"we can't check dishes for {str(word)[:40]!r}. "
                f"We can check for: {', '.join(_WORDS_FOR_ALLERGEN)}"
            )
        found.update(matches)
    return sorted(found)


def refuse_unstorable(text: str) -> str:
    """Control characters and broken Unicode would crash the database driver."""
    if any(unicodedata.category(character) in ("Cc", "Cs") for character in text):
        raise ValueError("contains characters we can't store")
    return text


def one_line(text: str) -> str:
    return " ".join(text.split())


class _Preferences(BaseModel):
    diet: Annotated[Diet, translate_with(_DIET_WORDS)]
    # Required on purpose: "not given" must never be read as "no allergies".
    allergens: Annotated[list[Allergen], BeforeValidator(translate_allergens)]
    city: Annotated[City, translate_with(_CITY_WORDS)]


class ProfileInput(_Preferences):
    """A profile filled in by a person."""

    address: Annotated[
        str,
        AfterValidator(one_line),
        AfterValidator(refuse_unstorable),
        Field(min_length=1, max_length=300),
    ]
    budget: int = Field(ge=1, le=1_000_000, description="Usual budget for an order, in rupees")


class EvalProfile(_Preferences):
    """The shorter profile the contest's automated tests send."""

    budget: int = Field(default=DEFAULT_BUDGET, ge=1, le=1_000_000)

    @property
    def address(self) -> str:
        return f"City centre, {self.city}"
