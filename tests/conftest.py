"""Shared test setup.

Tests wipe and refill their database, so they must never reach the real one.
A real environment variable beats the .env file, so setting DATABASE_URL here,
before the app is imported, keeps every test on the throwaway database.
"""

import os
from collections.abc import Iterator
from pathlib import Path
from threading import Thread
from time import sleep

import httpx2
import pytest
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).parent.parent

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:5433/twiggy_test"
)
if make_url(TEST_DATABASE_URL).host not in ("127.0.0.1", "localhost"):
    raise RuntimeError("Tests only run against a database on this machine.")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
# What Render does on the live server, so tests can check that /mcp accepts our address.
os.environ["RENDER_EXTERNAL_HOSTNAME"] = "twiggy.example"
# No test may spend our daily Gemini requests. This beats the real key in .env.
os.environ["GEMINI_API_KEY"] = ""

from app import weather  # noqa: E402
from app.db import get_engine  # noqa: E402  (must come after DATABASE_URL is set)
from app.main import app  # noqa: E402
from app.rate_limit import limiter  # noqa: E402


def alembic_config(connection: Connection) -> Config:
    """Migration settings that use the given connection instead of opening a new one."""
    config = Config(toml_file=ROOT / "pyproject.toml")
    config.attributes["connection"] = connection
    return config


@pytest.fixture(autouse=True)
def fresh_rate_limits() -> None:
    """Every test starts with nothing counted against it."""
    limiter.counts.clear()


@pytest.fixture(scope="session")
def migrated_engine() -> Engine:
    """Rebuild the test database from nothing, using the real migrations."""
    engine = get_engine()
    with engine.begin() as connection:
        connection.execute(text("drop schema public cascade"))
        connection.execute(text("create schema public"))
        command.upgrade(alembic_config(connection), "head")
    return engine


@pytest.fixture
def db(migrated_engine: Engine) -> Iterator[Session]:
    """A session whose work is always undone, so tests can't affect each other."""
    with migrated_engine.connect() as connection:
        outer = connection.begin()
        with Session(connection, join_transaction_mode="create_savepoint") as session:
            yield session
        outer.rollback()


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def server(migrated_engine: Engine) -> Iterator[str]:
    """The whole app on a real port. One for all tests: the MCP part can start only once."""
    running = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = Thread(target=running.run)
    thread.start()
    while not running.started:
        sleep(0.05)
        assert thread.is_alive(), "the server did not start"
    port = running.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    thread.join()


@pytest.fixture(autouse=True)
def no_real_weather(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test asks the real weather service, and none sees another test's weather."""

    def offline(*_: object, **__: object) -> None:
        raise httpx2.ConnectError("The tests are offline.")

    monkeypatch.setattr(weather, "_get", offline)
    monkeypatch.setattr(weather, "_known", {})
