"""Daily limits, so one visitor can't use up Genie for everyone, or spend our money."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.genie import usage
from app.genie.model import Reply
from app.models import ModelCall, User
from tests.test_models import add

REPLY = Reply(
    message=types.Content(role="model", parts=[types.Part(text="hi")]),
    model="some-model",
    input_tokens=900,
    output_tokens=40,
    seconds=1.5,
)


@pytest.fixture(autouse=True)
def small_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "genie_calls_per_user_per_day", 2)
    monkeypatch.setattr(get_settings(), "genie_calls_per_day", 3)


def make_user(db: Session) -> uuid.UUID:
    user = User(is_eval=True)
    add(db, user)
    return user.id


def test_each_call_is_written_down(db: Session) -> None:
    user = make_user(db)
    usage.record(db, user, REPLY)

    call = db.scalars(select(ModelCall)).one()

    assert (call.user_id, call.model) == (user, "some-model")
    assert (call.input_tokens, call.output_tokens, call.seconds) == (900, 40, 1.5)


def test_a_user_stops_at_their_own_limit(db: Session) -> None:
    asha, ravi = make_user(db), make_user(db)
    usage.record(db, asha, REPLY)
    assert usage.why_not_now(db, asha) is None
    usage.record(db, asha, REPLY)

    reason = usage.why_not_now(db, asha)

    assert reason is not None
    assert "your" in reason
    assert usage.why_not_now(db, ravi) is None


def test_everyone_stops_at_the_shared_limit(db: Session) -> None:
    for _ in range(3):
        usage.record(db, make_user(db), REPLY)

    reason = usage.why_not_now(db, make_user(db))

    assert reason is not None
    assert "everyone" in reason
    assert "your own AI" in reason


def test_calls_from_more_than_a_day_ago_do_not_count(db: Session) -> None:
    user = make_user(db)
    for _ in range(3):
        usage.record(db, user, REPLY)
    for call in db.scalars(select(ModelCall)):
        call.created_at = datetime.now(UTC) - timedelta(hours=24, minutes=1)
    db.flush()

    assert usage.why_not_now(db, user) is None
