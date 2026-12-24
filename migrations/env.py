"""Tells Alembic (the tool that changes the database tables) how to connect."""

from alembic import context
from sqlalchemy import Connection

from app.db import get_engine
from app.models import Base


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


# Tests hand us their own connection. Otherwise use the app's database.
shared_connection = context.config.attributes.get("connection")
if shared_connection is not None:
    run(shared_connection)
else:
    with get_engine().connect() as new_connection:
        run(new_connection)
