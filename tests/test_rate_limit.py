"""Nobody can flood the public link or guess passwords quickly."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rate_limit import MinuteLimiter, limiter

VISITOR = {"CF-Connecting-IP": "203.0.113.5"}


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_200.0  # the start of a minute

    def __call__(self) -> float:
        return self.now


def test_calls_over_the_limit_wait_until_the_next_minute() -> None:
    clock = FakeClock()
    limiter = MinuteLimiter(clock)

    assert [limiter.seconds_to_wait("login", "a", 2) for _ in range(2)] == [0, 0]
    clock.now += 15
    assert limiter.seconds_to_wait("login", "a", 2) == 45
    clock.now += 45
    assert limiter.seconds_to_wait("login", "a", 2) == 0


def test_people_and_actions_are_counted_separately() -> None:
    limiter = MinuteLimiter(FakeClock())

    assert limiter.seconds_to_wait("login", "a", 1) == 0
    assert limiter.seconds_to_wait("login", "b", 1) == 0
    assert limiter.seconds_to_wait("signup", "a", 1) == 0
    assert limiter.seconds_to_wait("login", "a", 1) > 0


def test_old_visitors_are_forgotten_so_memory_cannot_fill_up() -> None:
    clock = FakeClock()
    limiter = MinuteLimiter(clock)
    for visitor in range(100):
        limiter.seconds_to_wait("login", str(visitor), 5)

    clock.now += 60
    limiter.seconds_to_wait("login", "a", 5)

    assert len(limiter.counts) == 1


@pytest.fixture
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without this, a test that runs across the end of a minute would fail by chance."""
    monkeypatch.setattr(limiter, "_clock", FakeClock())


# Empty bodies: the limit must count bad requests too, and these never reach the database.
@pytest.mark.parametrize(
    ("path", "limit"), [("/api/login", 10), ("/api/signup", 10), ("/api/eval/token", 60)]
)
def test_public_routes_are_limited(frozen_clock: None, path: str, limit: int) -> None:
    client = TestClient(app)
    answers = [client.post(path, json={}, headers=VISITOR).status_code for _ in range(limit)]
    blocked = client.post(path, json={}, headers=VISITOR)
    someone_else = client.post(path, json={}, headers={"CF-Connecting-IP": "203.0.113.6"})

    assert answers == [422] * limit
    assert blocked.status_code == 429
    assert 1 <= int(blocked.headers["retry-after"]) <= 60
    assert someone_else.status_code == 422


def test_a_faked_forwarding_header_does_not_dodge_the_limit(frozen_clock: None) -> None:
    client = TestClient(app)
    for n in range(10):
        client.post("/api/login", json={}, headers=VISITOR | {"X-Forwarded-For": f"10.0.0.{n}"})

    blocked = client.post("/api/login", json={}, headers=VISITOR | {"X-Forwarded-For": "10.0.1.1"})

    assert blocked.status_code == 429
