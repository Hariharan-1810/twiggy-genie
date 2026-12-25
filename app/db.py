"""The database connection."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Base


@lru_cache
def get_engine() -> Engine:
    """Create the connection pool once and share it across requests."""
    return create_engine(
        get_settings().database_url.get_secret_value(),
        # Neon closes idle connections when it sleeps. Test each one before using it.
        pool_pre_ping=True,
        # Notice a connection that died silently within about a minute, instead of waiting on it.
        connect_args={
            "connect_timeout": 10,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
            "tcp_user_timeout": 60_000,  # milliseconds
        },
        # Leave the values out of SQL errors, because errors are logged and may hold an address.
        hide_parameters=True,
    )


def get_session() -> Iterator[Session]:
    """Give one request its own session. Anything not committed is undone at the end."""
    with Session(get_engine()) as session:
        yield session


def find[Row: Base](session: Session, table: type[Row], row_id: str) -> Row | None:
    """Look up a row by an id that came from outside.

    Ours are plain text. Anything else can't exist, and some of it would crash the driver.
    """
    if len(row_id) > 100 or not (row_id.isascii() and row_id.isprintable()):
        return None
    return session.get(table, row_id)
