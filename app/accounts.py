"""Users, passwords and keys.

A key is a long random string that says who is calling. Browsers keep one in a cookie
and AI assistants send one in a header. We store only its hash, so a leaked database
doesn't hand out working keys.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ApiToken, KeyKind, Profile, User
from app.passwords import hash_password, password_matches
from app.profile import CITY_CENTRES, EvalProfile, ProfileInput

LOGIN_LASTS = timedelta(days=30)
TEST_USERS_LAST = timedelta(days=2)
# Their password is in the README. Everyone who logs in gets a copy of their own.
SHARED_LOGINS = ("demo-veg@example.com", "demo-all@example.com")


class EmailTaken(Exception):
    """Someone already signed up with this email."""


def sign_up(session: Session, email: str, password: str, profile: ProfileInput) -> User:
    """Create the user and their profile together, so nobody exists without a profile."""
    user = User(email=email, password_hash=hash_password(password))
    session.add(user)
    try:
        session.flush()
    except IntegrityError as error:
        # The database decides, so two sign-ups at the same moment can't both win.
        session.rollback()
        raise EmailTaken from error
    save_profile(session, user.id, profile)
    return user


def create_eval_user(session: Session, profile: EvalProfile) -> User:
    """A fresh user for a guest or the contest's automated tests, without an email or password.

    Anyone can call this, so it also clears out old test users. Otherwise they would
    slowly fill our free database.
    """
    old = (
        select(User.id)
        .where(User.is_eval, User.created_at < datetime.now(UTC) - TEST_USERS_LAST)
        .limit(100)
        # Calls at the same moment each take different rows instead of blocking each other.
        .with_for_update(skip_locked=True)
    )
    session.execute(delete(User).where(User.id.in_(session.scalars(old).all())))

    user = User(is_eval=True)
    session.add(user)
    session.flush()
    save_profile(session, user.id, profile)
    return user


def change_password(session: Session, user: User, new: str) -> None:
    """Also ends every login and the key for AI apps: a lost phone may be the reason."""
    user.password_hash = hash_password(new)
    _cancel(session, ApiToken.user_id == user.id)


def copy_as_guest(session: Session, user: User) -> User:
    """A fresh guest with this user's profile, so visitors can't see or change each other's."""
    old = session.get_one(Profile, user.id)
    guest = create_eval_user(
        session,
        EvalProfile.model_validate(
            {
                "diet": old.diet,
                "allergens": old.allergens,
                "city": old.city,
                "budget": old.budget_rupees,
            }
        ),
    )
    session.get_one(Profile, guest.id).address = old.address
    return guest


def check_password(session: Session, email: str, password: str) -> User | None:
    """Return the user if the email and password match."""
    user = session.scalar(select(User).where(User.email == email))
    matches = password_matches(user.password_hash if user else None, password)
    return user if matches else None


def save_profile(session: Session, user_id: uuid.UUID, new: ProfileInput | EvalProfile) -> None:
    lat, lng = CITY_CENTRES[new.city]
    session.merge(
        Profile(
            user_id=user_id,
            address=new.address,
            city=new.city,
            lat=lat,
            lng=lng,
            diet=new.diet,
            allergens=new.allergens,
            budget_rupees=new.budget,
        )
    )


def create_key(session: Session, user_id: uuid.UUID, kind: KeyKind) -> str:
    """Return a new key. This is the only moment it can be read."""
    if kind == "mcp":
        # One at a time, so making a new key also cancels a lost one. Locking the user
        # makes simultaneous calls take turns, or each could leave a working key.
        session.execute(select(User.id).where(User.id == user_id).with_for_update())
        _cancel(session, ApiToken.user_id == user_id, ApiToken.kind == "mcp")
    key = f"tg_{secrets.token_urlsafe(32)}"
    session.add(ApiToken(user_id=user_id, token_hash=_hash_key(key), kind=kind))
    return key


def mcp_key_made_at(session: Session, user_id: uuid.UUID) -> datetime | None:
    """When the working key for AI apps was made. We can't show the key: only its hash is stored."""
    return session.scalar(
        select(ApiToken.created_at).where(
            ApiToken.user_id == user_id, ApiToken.kind == "mcp", ApiToken.revoked_at.is_(None)
        )
    )


def find_key(session: Session, key: str) -> ApiToken | None:
    """Return the stored key if it still works."""
    found = session.scalar(
        select(ApiToken).where(ApiToken.token_hash == _hash_key(key), ApiToken.revoked_at.is_(None))
    )
    if found and found.kind == "web" and found.created_at < datetime.now(UTC) - LOGIN_LASTS:
        return None
    return found


def log_out_everywhere(session: Session, user_id: uuid.UUID) -> None:
    """End the login on every device, so a lost phone is logged out too."""
    _cancel(session, ApiToken.user_id == user_id, ApiToken.kind == "web")


def _cancel(session: Session, *which: ColumnElement[bool]) -> None:
    session.execute(
        update(ApiToken).where(*which, ApiToken.revoked_at.is_(None)).values(revoked_at=func.now())
    )


def _hash_key(key: str) -> str:
    # A fast hash is fine here: a key is 32 random bytes, so it can't be guessed.
    # Passwords are guessable, so they get the slow hash in passwords.py.
    return hashlib.sha256(key.encode()).hexdigest()
