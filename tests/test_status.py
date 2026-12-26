"""The status page must tell the truth, above all when something is down."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.genie import usage
from app.main import app
from tests.shop import make_person, open_market
from tests.test_genie_usage import REPLY


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.state.genie_model = object()
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_everything_is_up(client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    open_market(db)
    monkeypatch.setattr(get_settings(), "genie_calls_per_day", 10)
    usage.record(db, make_person(db).user_id, REPLY)
    app.dependency_overrides[get_session] = lambda: db

    status = client.get("/api/status").json()

    assert status == {
        "version": "local",
        "database": True,
        "dishes": 8,
        "genie": True,
        "genie_answers_left": 9,
    }


def test_a_broken_database_is_said_and_not_hidden_behind_an_error(client: TestClient) -> None:
    nowhere = create_engine("postgresql+psycopg://x:x@127.0.0.1:1/x?connect_timeout=1")
    with Session(nowhere) as session:
        app.dependency_overrides[get_session] = lambda: session
        response = client.get("/api/status")

    assert response.status_code == 200
    assert response.json()["database"] is False
    assert response.json()["genie"] is False, "Genie needs the database to remember the chat"


def test_genie_without_a_model_is_down(client: TestClient, db: Session) -> None:
    app.state.genie_model = None
    app.dependency_overrides[get_session] = lambda: db
    assert client.get("/api/status").json()["genie"] is False
