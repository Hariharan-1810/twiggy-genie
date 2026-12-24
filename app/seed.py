"""Loads the restaurants and dishes into the database.

Run it with: uv run python -m app.seed
It is safe to run again: existing rows are updated, never copied.
"""

from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import get_engine
from app.descriptions import clean_description
from app.models import Allergen, Base, Dish, Restaurant, VegType

DATA_DIR = Path(__file__).parent.parent / "data" / "raw"

# Names are shown to AI assistants, so only short, plain names are accepted.
PlainName = Annotated[str, Field(pattern=r"^[A-Za-z0-9 ()]+$", max_length=60)]


class _Row(BaseModel):
    """A row from the dataset. A missing, extra or wrongly typed field stops the load."""

    model_config = ConfigDict(extra="forbid", strict=True)


class RestaurantRow(_Row):
    id: Annotated[str, Field(pattern=r"^R\d{3}$")]
    name: PlainName
    city: PlainName
    cuisine: PlainName
    description: str
    lat: float
    lng: float
    rating: float
    open_hours: Annotated[str, Field(pattern=r"^\d\d:\d\d-\d\d:\d\d$")]
    is_open: bool
    price_band: int


class DishRow(_Row):
    id: Annotated[str, Field(pattern=r"^D\d{4}$")]
    restaurant_id: str
    name: PlainName
    veg_type: VegType
    jain_friendly: bool
    spice_level: int
    allergens: list[Allergen]
    price: int
    prep_minutes: int
    rating: float


def _restaurant_values(row: RestaurantRow) -> dict[str, Any]:
    description, flagged = clean_description(row.description, cuisine=row.cuisine, city=row.city)
    return row.model_dump() | {"description": description, "injection_flag": flagged}


def _dish_values(row: DishRow) -> dict[str, Any]:
    return row.model_dump(exclude={"price"}) | {"price_rupees": row.price}


def _save(session: Session, table: type[Base], rows: list[dict[str, Any]]) -> None:
    """Insert every row, or update it when its id is already there."""
    statement = insert(table)
    changes = {name: statement.excluded[name] for name in rows[0] if name != "id"}
    session.execute(statement.on_conflict_do_update(index_elements=["id"], set_=changes), rows)


def seed(session: Session, data_dir: Path = DATA_DIR) -> tuple[int, int]:
    """Load both files and return how many restaurants and dishes were saved.

    Both files are checked completely before anything is written.
    """
    restaurants = TypeAdapter(list[RestaurantRow]).validate_json(
        (data_dir / "restaurants.json").read_bytes()
    )
    dishes = TypeAdapter(list[DishRow]).validate_json((data_dir / "dishes.json").read_bytes())

    _save(session, Restaurant, [_restaurant_values(row) for row in restaurants])
    _save(session, Dish, [_dish_values(row) for row in dishes])
    return len(restaurants), len(dishes)


def main() -> None:
    engine = get_engine()
    with Session(engine) as session:
        restaurants, dishes = seed(session)
        session.commit()
    print(f"Loaded {restaurants} restaurants and {dishes} dishes into {engine.url.host}")


if __name__ == "__main__":
    main()
