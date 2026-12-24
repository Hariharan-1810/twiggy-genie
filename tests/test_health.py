from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, render_git_commit="abc123"
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_healthz_says_ok_and_which_version_is_running(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "commit": "abc123"}


def test_healthz_answers_head_requests_from_uptime_monitors(client: TestClient) -> None:
    response = client.head("/healthz")

    assert response.status_code == 200
    assert response.content == b""


def test_healthz_rejects_writes(client: TestClient) -> None:
    assert client.post("/healthz").status_code == 405


def test_api_docs_build_without_warnings(client: TestClient) -> None:
    # pytest turns warnings into errors, so a duplicate route name fails here.
    assert client.get("/openapi.json").status_code == 200
