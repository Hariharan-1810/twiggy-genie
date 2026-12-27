"""Sign up, log in, profile and keys, tested through the real web API."""

import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.orm import Session

from app import accounts
from app import api as web_api
from app.accounts import create_eval_user, create_key, find_key
from app.db import get_session
from app.main import app
from app.models import ApiToken, Profile, User
from app.profile import EvalProfile
from app.rate_limit import limiter

PASSWORD = "correct horse battery"
SIGN_UP: dict[str, Any] = {
    "email": "Asha@Example.com",
    "password": PASSWORD,
    "diet": "veg",
    "allergens": ["Groundnuts"],
    "city": "Bengaluru",
    "address": "12 MG Road",
    "budget": 400,
}
PROFILE = {
    "email": "asha@example.com",
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "address": "12 MG Road",
    "budget": 400,
}
EVAL = {"diet": "jain", "allergens": ["peanut"], "city": "Pune", "budget": 500}


@pytest.fixture
def api(db: Session) -> Iterator[None]:
    """The app, using the test's own database session."""
    app.dependency_overrides[get_session] = lambda: db
    yield
    app.dependency_overrides.clear()


def browser() -> TestClient:
    # https, because the login cookie is never sent over plain http.
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def client(api: None) -> TestClient:
    return browser()


@pytest.fixture
def asha(client: TestClient) -> TestClient:
    """A browser that has just signed up as Asha."""
    assert client.post("/api/signup", json=SIGN_UP).status_code == 201
    return client


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# --- Sign up ---


def test_sign_up_creates_the_account_and_logs_in(client: TestClient) -> None:
    response = client.post("/api/signup", json=SIGN_UP)

    assert response.status_code == 201
    assert response.json() == PROFILE
    assert client.get("/api/profile").json() == PROFILE


def test_the_password_and_the_login_key_are_never_stored_readable(
    asha: TestClient, db: Session
) -> None:
    user = db.scalars(select(User)).one()
    key = db.scalars(select(ApiToken)).one()

    assert user.password_hash is not None
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    assert key.token_hash != asha.cookies["genie_session"]


def test_the_login_cookie_is_out_of_reach_of_scripts_and_other_sites(client: TestClient) -> None:
    cookie = client.post("/api/signup", json=SIGN_UP).headers["set-cookie"].lower()

    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=strict" in cookie


def test_an_email_can_only_sign_up_once(asha: TestClient, db: Session) -> None:
    response = browser().post("/api/signup", json=SIGN_UP | {"email": "ASHA@example.com"})

    assert response.status_code == 409
    assert "set-cookie" not in response.headers
    assert len(db.scalars(select(User)).all()) == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("email", "not-an-email"),
        ("password", "short"),
        ("password", "x" * 129),
        ("password", "broken \ud800 text"),
        ("allergens", ["mustard"]),
        ("city", "Kolkata"),
    ],
)
def test_a_bad_sign_up_is_refused_and_says_which_field(
    client: TestClient, db: Session, field: str, value: Any
) -> None:
    # Python's own encoder, because the test client refuses to send broken Unicode.
    body = json.dumps(SIGN_UP | {field: value})
    response = client.post(
        "/api/signup", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert [problem["field"] for problem in response.json()["detail"]] == [field]
    assert db.scalars(select(User)).all() == []


def test_errors_never_repeat_what_was_typed(client: TestClient) -> None:
    response = client.post("/api/signup", json=SIGN_UP | {"password": "hunter2"})

    assert response.status_code == 422
    assert "hunter2" not in response.text


# --- Log in and out ---


def test_log_in_works_from_another_browser(asha: TestClient) -> None:
    other = browser()

    response = other.post("/api/login", json={"email": "asha@EXAMPLE.com", "password": PASSWORD})

    assert response.status_code == 200
    assert response.json() == PROFILE
    assert other.get("/api/profile").json() == PROFILE


def test_a_wrong_password_and_an_unknown_email_get_the_same_answer(asha: TestClient) -> None:
    wrong = browser().post("/api/login", json={"email": "asha@example.com", "password": "nope"})
    unknown = browser().post("/api/login", json={"email": "x@example.com", "password": "nope"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers


def test_logging_out_cancels_the_key_itself(asha: TestClient) -> None:
    stolen = asha.cookies["genie_session"]

    assert asha.post("/api/logout").status_code == 204

    assert "genie_session" not in asha.cookies
    assert browser().get("/api/profile", headers=bearer(stolen)).status_code == 401


def test_logging_out_on_one_device_logs_out_a_lost_phone_too(asha: TestClient, db: Session) -> None:
    user = db.scalars(select(User).where(User.email == "asha@example.com")).one()
    someone_else = create_eval_user(db, EvalProfile(diet="veg", allergens=[], city="Pune"))
    lost_phone, claude = (create_key(db, user.id, kind) for kind in ("web", "mcp"))
    others = create_key(db, someone_else.id, "web")

    def works(key: str) -> bool:
        return browser().get("/api/profile", headers=bearer(key)).status_code == 200

    assert works(lost_phone)
    asha.post("/api/logout")

    assert not works(lost_phone)
    assert works(claude), "the key for AI apps has its own way to be cancelled"
    assert works(others), "nobody else is logged out"


def test_the_page_can_say_when_the_key_was_made_but_never_shows_it_again(asha: TestClient) -> None:
    assert asha.get("/api/mcp-token").json() == {"made_at": None}

    key = asha.post("/api/mcp-token").json()["token"]
    shown = asha.get("/api/mcp-token")

    made = datetime.fromisoformat(shown.json()["made_at"])
    assert abs(datetime.now(UTC) - made) < timedelta(minutes=1)
    assert key not in shown.text
    # An AI has no business here, and nor has someone who isn't logged in.
    assert browser().get("/api/mcp-token", headers=bearer(key)).status_code == 403
    assert browser().get("/api/mcp-token").status_code == 401


GUEST = {"diet": "veg", "allergens": ["peanut"], "city": "Pune"}


def test_a_guest_starts_without_an_email_and_is_logged_in(client: TestClient) -> None:
    response = client.post("/api/guest", json=GUEST)

    assert response.status_code == 201
    assert response.json() == GUEST | {
        "email": None,
        "address": "City centre, Pune",
        "budget": 500,
    }
    assert client.get("/api/profile").json() == response.json()
    assert "HttpOnly" in response.headers["set-cookie"]


def test_every_guest_is_a_new_person_and_can_change_their_profile(client: TestClient) -> None:
    first, second = browser(), browser()
    for guest in (first, second):
        guest.post("/api/guest", json=GUEST)
    changed = GUEST | {"address": "12 MG Road", "budget": 900, "allergens": ["egg"]}

    assert first.put("/api/profile", json=changed).status_code == 200

    assert second.get("/api/profile").json()["allergens"] == ["peanut"]


def test_old_guests_are_deleted_like_the_test_users(client: TestClient, db: Session) -> None:
    client.post("/api/guest", json=GUEST)
    db.execute(update(User).values(created_at=datetime.now(UTC) - timedelta(days=3)))

    browser().post("/api/guest", json=GUEST)

    assert db.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.parametrize("body", [{}, GUEST | {"allergens": None}, GUEST | {"diet": "vegan"}])
def test_a_guest_must_answer_the_safety_questions(client: TestClient, body: Any) -> None:
    assert client.post("/api/guest", json=body).status_code == 422


def test_one_visitor_cannot_make_guests_without_end(client: TestClient) -> None:
    replies = [client.post("/api/guest", json=GUEST).status_code for _ in range(11)]
    assert replies == [201] * 10 + [429]


def test_a_login_ends_after_30_days(asha: TestClient, db: Session) -> None:
    day = timedelta(days=1)
    db.execute(update(ApiToken).values(created_at=datetime.now(UTC) - 29 * day))
    assert asha.get("/api/profile").status_code == 200

    db.execute(update(ApiToken).values(created_at=datetime.now(UTC) - 31 * day))
    assert asha.get("/api/profile").status_code == 401


# --- Profile ---


@pytest.mark.parametrize(
    "headers",
    [{}, bearer("made-up"), {"Authorization": "Bearer "}, {"Authorization": "Basic abc"}],
)
def test_the_profile_needs_a_valid_key(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/profile", headers=headers).status_code == 401


def test_a_profile_can_be_changed(asha: TestClient, db: Session) -> None:
    new = {
        "diet": "nonveg",
        "allergens": ["egg", "soy"],
        "city": "Pune",
        "address": "1 FC Road",
        "budget": 900,
    }

    response = asha.put("/api/profile", json=new)

    assert response.status_code == 200
    assert asha.get("/api/profile").json() == new | {"email": "asha@example.com"}
    # The map point moves with the city, or delivery times would be wrong.
    assert db.scalars(select(Profile.lat)).one() == 18.5204


def test_a_bad_change_leaves_the_profile_alone(asha: TestClient) -> None:
    changed = {k: v for k, v in PROFILE.items() if k != "email"} | {"allergens": ["mustard"]}

    assert asha.put("/api/profile", json=changed).status_code == 422
    assert asha.get("/api/profile").json() == PROFILE


def test_one_user_never_sees_or_changes_another(asha: TestClient) -> None:
    ravi = browser()
    ravi.post("/api/signup", json=SIGN_UP | {"email": "ravi@example.com", "allergens": []})
    ravi.put("/api/profile", json=SIGN_UP | {"allergens": ["egg"]})

    assert ravi.get("/api/profile").json()["email"] == "ravi@example.com"
    assert asha.get("/api/profile").json() == PROFILE


# --- Keys for AI assistants ---


def test_an_mcp_key_identifies_its_owner(asha: TestClient) -> None:
    token = asha.post("/api/mcp-token").json()["token"]

    assert browser().get("/api/profile", headers=bearer(token)).json() == PROFILE


def test_an_mcp_key_cannot_change_the_profile_or_make_keys(asha: TestClient) -> None:
    # An assistant that was tricked must not be able to remove an allergy.
    token = asha.post("/api/mcp-token").json()["token"]
    assistant = browser()
    safe = {k: v for k, v in PROFILE.items() if k != "email"} | {"allergens": []}

    assert assistant.put("/api/profile", json=safe, headers=bearer(token)).status_code == 403
    assert assistant.post("/api/mcp-token", headers=bearer(token)).status_code == 403
    assistant.cookies.set("genie_session", token)
    assert assistant.put("/api/profile", json=safe).status_code == 403
    assert asha.get("/api/profile").json() == PROFILE


def test_a_new_mcp_key_cancels_the_old_one_but_not_the_login(asha: TestClient) -> None:
    old = asha.post("/api/mcp-token").json()["token"]
    new = asha.post("/api/mcp-token").json()["token"]

    assert browser().get("/api/profile", headers=bearer(old)).status_code == 401
    assert browser().get("/api/profile", headers=bearer(new)).status_code == 200
    assert asha.get("/api/profile").status_code == 200


def test_an_mcp_key_does_not_expire(asha: TestClient, db: Session) -> None:
    token = asha.post("/api/mcp-token").json()["token"]
    db.execute(update(ApiToken).values(created_at=datetime.now(UTC) - timedelta(days=60)))

    assert find_key(db, token) is not None


def test_making_keys_at_the_same_moment_leaves_only_one_working(migrated_engine: Engine) -> None:
    # Needs real, separate connections, so this test saves its rows and cleans up itself.
    with Session(migrated_engine) as session:
        user_id = create_eval_user(session, EvalProfile.model_validate(EVAL)).id
        session.commit()

    def make_key(_: int) -> None:
        with Session(migrated_engine) as session:
            create_key(session, user_id, "mcp")
            session.commit()

    try:
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(make_key, range(24)))
        with Session(migrated_engine) as session:
            working = select(func.count()).where(
                ApiToken.user_id == user_id, ApiToken.revoked_at.is_(None)
            )
            assert session.scalar(working) == 1
    finally:
        with Session(migrated_engine) as session:
            session.execute(delete(User).where(User.id == user_id))
            session.commit()


# --- The contest's test users ---


def test_eval_token_has_exactly_the_agreed_shape(client: TestClient) -> None:
    response = client.post("/api/eval/token", json=EVAL)

    assert response.status_code == 200
    assert list(response.json()) == ["token"]
    assert "set-cookie" not in response.headers


def test_an_eval_token_belongs_to_a_user_with_that_profile(client: TestClient) -> None:
    token = client.post("/api/eval/token", json=EVAL).json()["token"]

    assert client.get("/api/profile", headers=bearer(token)).json() == EVAL | {
        "email": None,
        "address": "City centre, Pune",
    }


def test_every_eval_token_is_a_fresh_user(client: TestClient, db: Session) -> None:
    first = client.post("/api/eval/token", json=EVAL).json()["token"]
    second = client.post("/api/eval/token", json=EVAL).json()["token"]

    owners = {key.user_id for t in (first, second) if (key := find_key(db, t))}
    assert len(owners) == 2


@pytest.mark.parametrize(
    "body",
    [{}, [], EVAL | {"allergens": None}, EVAL | {"diet": "vegan"}, EVAL | {"budget": 10**12}],
)
def test_a_bad_eval_profile_is_refused(client: TestClient, db: Session, body: Any) -> None:
    assert client.post("/api/eval/token", json=body).status_code == 422
    assert db.scalars(select(User)).all() == []


def test_old_test_users_are_deleted_but_real_users_never_are(asha: TestClient, db: Session) -> None:
    old = asha.post("/api/eval/token", json=EVAL).json()["token"]
    db.execute(update(User).values(created_at=datetime.now(UTC) - timedelta(days=3)))
    recent = asha.post("/api/eval/token", json=EVAL).json()["token"]
    asha.post("/api/eval/token", json=EVAL)

    assert find_key(db, old) is None
    assert find_key(db, recent) is not None
    assert asha.get("/api/profile").json() == PROFILE


def test_one_user_cannot_keep_the_server_busy(
    asha: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web_api, "CALLS_PER_MINUTE", 3)
    monkeypatch.setattr(limiter, "_clock", lambda: 0.0)  # so a new minute can't start halfway
    ravi = browser()
    ravi.post("/api/guest", json=GUEST)

    codes = [asha.get("/api/profile").status_code for _ in range(4)]

    assert codes == [200, 200, 200, 429]
    assert ravi.get("/api/profile").status_code == 200, "nobody else has to wait"


def test_a_misspelt_cart_field_is_refused_not_ignored(asha: TestClient) -> None:
    reply = asha.post("/api/cart", json={"dish_id": "DOSA", "Quantity": 3})
    assert reply.status_code == 422
    assert "Quantity" in reply.text


def test_guessing_one_password_from_many_addresses_is_slowed_down(
    asha: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limiter, "_clock", lambda: 0.0)  # so a new minute can't start halfway
    guess = {"email": "Asha@example.com", "password": "wrong-password"}
    codes = [
        browser().post("/api/login", json=guess, headers={"cf-connecting-ip": f"1.1.1.{n}"})
        for n in range(11)
    ]
    assert [reply.status_code for reply in codes] == [401] * 10 + [429]

    # Another account isn't slowed down by that.
    other = {"email": "ravi@example.com", "password": "wrong-password"}
    assert browser().post("/api/login", json=other).status_code == 401


def test_a_shared_test_login_gives_everyone_their_own_copy(client: TestClient) -> None:
    """Its password is in the README. Nobody may see or change what the last visitor did."""
    demo = SIGN_UP | {"email": accounts.SHARED_LOGINS[0]}
    client.post("/api/signup", json=demo)
    first, second = browser(), browser()

    for visitor in (first, second):
        reply = visitor.post("/api/login", json={k: demo[k] for k in ("email", "password")})
        assert reply.json() == PROFILE | {"email": None}
    changed = PROFILE | {"allergens": []}
    del changed["email"]
    first.put("/api/profile", json=changed)
    first.post("/api/logout")

    assert second.get("/api/profile").json()["allergens"] == ["peanut"]
    third = browser()
    third.post("/api/login", json={k: demo[k] for k in ("email", "password")})
    assert third.get("/api/profile").json()["allergens"] == ["peanut"]


def test_a_new_password_ends_every_other_login_and_key(asha: TestClient) -> None:
    """Someone who changes it may have lost a phone, or a key."""
    old, new = SIGN_UP["password"], "a-brand-new-one"
    thief = browser()
    thief.post("/api/login", json={"email": "asha@example.com", "password": old})
    key = asha.post("/api/mcp-token").json()["token"]

    assert asha.put("/api/password", json={"old": old, "new": new}).status_code == 204

    assert asha.get("/api/profile").status_code == 200, "this browser stays logged in"
    assert thief.get("/api/profile").status_code == 401
    assert browser().get("/api/profile", headers=bearer(key)).status_code == 401
    logins = [
        browser().post("/api/login", json={"email": "asha@example.com", "password": password})
        for password in (old, new)
    ]
    assert [reply.status_code for reply in logins] == [401, 200]


def test_a_new_password_needs_the_old_one_and_the_website(asha: TestClient) -> None:
    old = SIGN_UP["password"]
    key = asha.post("/api/mcp-token").json()["token"]

    wrong = asha.put("/api/password", json={"old": "not-the-old-one", "new": "a-brand-new-one"})
    assert wrong.status_code == 403
    assert asha.put("/api/password", json={"old": old, "new": "short"}).status_code == 422
    ai = browser().put("/api/password", json={"old": old, "new": "x" * 9}, headers=bearer(key))
    assert ai.status_code == 403
    guest = browser()
    guest.post("/api/guest", json=GUEST)
    assert guest.put("/api/password", json={"old": "x", "new": "x" * 9}).status_code == 403

    assert asha.post("/api/login", json={"email": "asha@example.com", "password": old}).is_success


def test_guessing_the_old_password_is_slowed_down(
    asha: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limiter, "_clock", lambda: 0.0)
    codes = [
        asha.put("/api/password", json={"old": "guess", "new": "x" * 9}).status_code
        for _ in range(11)
    ]
    assert codes == [403] * 10 + [429]
