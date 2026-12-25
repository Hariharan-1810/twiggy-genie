"""Database tables.

Money is whole rupees, like the dataset. Times are stored in UTC.
The CHECK rules here are a last line of defence: even if our code has a bug,
the database refuses unsafe data.
"""

import uuid
from datetime import datetime
from typing import Any, ClassVar, Literal, get_args

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    MetaData,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# The only allowed values. The database rules below are built from the same lists.
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]
VegType = Literal["veg", "egg", "nonveg"]
Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
KeyKind = Literal["web", "mcp"]


def _sql_list(allowed: Any) -> str:
    return ", ".join(f"'{value}'" for value in get_args(allowed))


class Base(DeclarativeBase):
    # Predictable names for every rule, so migrations can refer to them.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        str: Text,
        list[str]: ARRAY(Text),
        datetime: DateTime(timezone=True),
    }


# --- The catalogue, loaded from the dataset ---


class Restaurant(Base):
    __tablename__ = "restaurants"
    __table_args__ = (Index(None, "city", "cuisine"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str]
    cuisine: Mapped[str]
    # Already cleaned. The original text is never stored, so no tool can leak it.
    description: Mapped[str]
    injection_flag: Mapped[bool]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    # Shown to users only. is_open alone decides whether orders are accepted.
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint(f"veg_type in ({_sql_list(VegType)})", name="veg_type_known"),
        CheckConstraint("not jain_friendly or veg_type = 'veg'", name="jain_is_veg"),
        CheckConstraint(
            f"allergens <@ array[{_sql_list(Allergen)}]::text[]", name="allergens_known"
        ),
        CheckConstraint("spice_level between 0 and 5", name="spice_level_range"),
        CheckConstraint("price_rupees > 0", name="price_positive"),
        CheckConstraint("prep_minutes > 0", name="prep_positive"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    # Never empty by accident: a missing list is refused, not treated as "safe".
    allergens: Mapped[list[str]]
    price_rupees: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]


# --- People ---


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "is_eval or (email is not null and password_hash is not null)",
            name="real_users_can_log_in",
        ),
        CheckConstraint("email = lower(email)", name="email_lowercase"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str | None] = mapped_column(unique=True)
    password_hash: Mapped[str | None]
    # Made by /api/eval/token for automated tests. These users can't log in.
    is_eval: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Profile(Base):
    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint(f"diet in ({_sql_list(Diet)})", name="diet_known"),
        CheckConstraint("budget_rupees > 0", name="budget_positive"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    address: Mapped[str]
    city: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    diet: Mapped[str]
    allergens: Mapped[list[str]]
    budget_rupees: Mapped[int]


class ApiToken(Base):
    """A key that says who is calling. Only its hash is stored, like a password.

    "web" is a browser login. "mcp" is given to an AI assistant and can do less.
    """

    __tablename__ = "api_tokens"
    __table_args__ = (CheckConstraint(f"kind in ({_sql_list(KeyKind)})", name="kind_known"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    revoked_at: Mapped[datetime | None]


# --- Shopping ---


class Cart(Base):
    """One cart per user, holding dishes from one restaurant at a time."""

    __tablename__ = "carts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    restaurant_id: Mapped[str | None] = mapped_column(ForeignKey("restaurants.id"))


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.user_id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]


class OrderConfirmation(Base):
    """Proof that this exact cart was previewed. place_order can't work without one."""

    __tablename__ = "order_confirmations"
    __table_args__ = (
        UniqueConstraint("id", "user_id"),  # lets orders check the owner too
        CheckConstraint("total_rupees > 0", name="total_positive"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # A fingerprint of the cart. If the cart changes, the confirmation stops working.
    cart_hash: Mapped[str]
    total_rupees: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    # True when the user was asked again, because the order is big or over their budget.
    asked_twice: Mapped[bool] = mapped_column(default=False, server_default=false())
    used_at: Mapped[datetime | None]


class Order(Base):
    """The status isn't stored: it is worked out from placed_at and the clock."""

    __tablename__ = "orders"
    __table_args__ = (
        Index(None, "user_id", "placed_at"),
        # Checks id and owner together, so nobody can use someone else's confirmation.
        ForeignKeyConstraint(
            ["confirmation_id", "user_id"],
            ["order_confirmations.id", "order_confirmations.user_id"],
        ),
        CheckConstraint("total_rupees > 0", name="total_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # Unique: a double click or a retry can never create two orders.
    confirmation_id: Mapped[str] = mapped_column(unique=True)
    total_rupees: Mapped[int]
    prep_minutes: Mapped[int]
    travel_minutes: Mapped[int]
    delivery_address: Mapped[str]
    placed_at: Mapped[datetime]
    cancelled_at: Mapped[datetime | None]


class OrderItem(Base):
    """Name and price are copied, so later menu changes don't rewrite past orders."""

    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    name: Mapped[str]
    price_rupees: Mapped[int]
    quantity: Mapped[int]


# --- Genie ---


class ChatTurn(Base):
    """One question and everything Genie did to answer it, in the model's own format."""

    __tablename__ = "chat_turns"
    __table_args__ = (Index(None, "user_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    messages: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ModelCall(Base):
    """One request to the AI model: what it used and how long it took."""

    __tablename__ = "model_calls"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    model: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    seconds: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
