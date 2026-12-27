"""The web API. The rules live in the other files; this is only the doorway."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy.orm import Session

from app import accounts, cart, catalogue, orders
from app.cart import CartOut
from app.catalogue import Menu, SearchFilters, SearchResult, WithoutAllergens
from app.db import get_session
from app.errors import NotFound
from app.ideas import Ideas, get_ideas
from app.models import ApiToken, Profile, User
from app.orders import OrderOut, PlaceResult, Preview
from app.profile import EvalProfile, ProfileInput, refuse_unstorable
from app.rate_limit import limit, limiter, too_many
from app.weather import Readings, weather_in

COOKIE = "genie_session"
CALLS_PER_MINUTE = 240  # for one user. An open page needs about 15

router = APIRouter(prefix="/api")

SessionDep = Annotated[Session, Depends(get_session)]
Email = Annotated[EmailStr, AfterValidator(str.lower)]
# The upper limit stops someone sending a huge password to keep the server busy.
Password = Annotated[str, AfterValidator(refuse_unstorable), Field(max_length=128)]


class SignUp(ProfileInput):
    email: Email
    password: Annotated[Password, Field(min_length=8)]


class LogIn(BaseModel):
    email: Email
    password: Password


class NewPassword(BaseModel):
    old: Password
    new: Annotated[Password, Field(min_length=8)]


class ProfileOut(BaseModel):
    email: str | None  # the contest's test users have none
    diet: str
    allergens: list[str]
    city: str
    address: str
    budget: int


class TokenOut(BaseModel):
    token: str


class AboutToken(BaseModel):
    made_at: datetime | None


class CartChange(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt "quantity" must not mean 1

    dish_id: str
    quantity: int = 1
    replace_cart: bool = False


class PlaceOrder(BaseModel):
    confirmation_id: str


# --- Who is calling? ---


def the_key(
    header: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ] = None,
    cookie: Annotated[str | None, Cookie(alias=COOKIE, include_in_schema=False)] = None,
) -> str | None:
    """The key that was sent, in the Authorization header or the login cookie. Not checked yet."""
    return header.credentials if header else cookie


Key = Annotated[str | None, Depends(the_key)]


def signed_in(session: SessionDep, key: Key) -> ApiToken:
    """Any working key."""
    found = accounts.find_key(session, key) if key else None
    if found is None:
        raise HTTPException(401, "Please log in.", headers={"WWW-Authenticate": "Bearer"})
    if wait := limiter.seconds_to_wait("api", str(found.user_id), CALLS_PER_MINUTE):
        raise too_many(wait)
    return found


SignedIn = Annotated[ApiToken, Depends(signed_in)]


def signed_in_on_the_website(caller: SignedIn) -> ApiToken:
    """Refuse AI assistants, so a tricked one can't remove an allergy or make more keys."""
    if caller.kind != "web":
        raise HTTPException(403, "Only you can do this, after logging in on the website.")
    return caller


WebUser = Annotated[ApiToken, Depends(signed_in_on_the_website)]


def the_profile(caller: SignedIn, session: SessionDep) -> Profile:
    return session.get_one(Profile, caller.user_id)


# The person whose cart and orders these are. No route takes a user id.
Person = Annotated[Profile, Depends(the_profile)]


# --- Accounts ---


@router.post("/signup", status_code=201, dependencies=[limit("signup", 10)])
def sign_up(body: SignUp, session: SessionDep, response: Response) -> ProfileOut:
    try:
        user = accounts.sign_up(session, body.email, body.password, body)
    except accounts.EmailTaken:
        raise HTTPException(409, "This email already has an account. Please log in.") from None
    return _log_in(session, user, response)


@router.post("/guest", status_code=201, dependencies=[limit("guest", 10)])
def start_as_guest(body: EvalProfile, session: SessionDep, response: Response) -> ProfileOut:
    """Try Genie without an email. The account is deleted after 2 days, like the test users."""
    return _log_in(session, accounts.create_eval_user(session, body), response)


@router.post("/login", dependencies=[limit("login", 10)])
def log_in(body: LogIn, session: SessionDep, response: Response) -> ProfileOut:
    # Also for each account, against guessing one password from many addresses.
    if wait := limiter.seconds_to_wait("login_account", body.email, 10):
        raise too_many(wait)
    user = accounts.check_password(session, body.email, body.password)
    if user is None:
        raise HTTPException(401, "Wrong email or password.")
    if user.email in accounts.SHARED_LOGINS:
        user = accounts.copy_as_guest(session, user)
    return _log_in(session, user, response)


@router.post("/logout", status_code=204)
def log_out(caller: WebUser, session: SessionDep, response: Response) -> None:
    accounts.log_out_everywhere(session, caller.user_id)
    session.commit()
    response.delete_cookie(COOKIE, httponly=True, secure=True, samesite="strict")


@router.get("/profile")
def read_profile(caller: SignedIn, session: SessionDep) -> ProfileOut:
    return _profile(session, session.get_one(User, caller.user_id))


@router.put("/profile")
def change_profile(body: ProfileInput, caller: WebUser, session: SessionDep) -> ProfileOut:
    accounts.save_profile(session, caller.user_id, body)
    session.commit()
    return _profile(session, session.get_one(User, caller.user_id))


@router.put("/password", status_code=204)
def change_password(
    body: NewPassword, caller: WebUser, session: SessionDep, response: Response
) -> None:
    """Needs the old one. It logs out every other device and cancels the key for AI apps."""
    if wait := limiter.seconds_to_wait("password", str(caller.user_id), 10):
        raise too_many(wait)
    user = session.get_one(User, caller.user_id)
    if user.email is None or not accounts.check_password(session, user.email, body.old):
        raise HTTPException(403, "The old password is wrong.")
    accounts.change_password(session, user, body.new)
    _log_in(session, user, response)  # a new login for this browser only


@router.get("/mcp-token")
def about_mcp_token(caller: WebUser, session: SessionDep) -> AboutToken:
    """Is there a key for AI assistants, and since when? The key itself is never shown again."""
    return AboutToken(made_at=accounts.mcp_key_made_at(session, caller.user_id))


@router.post("/mcp-token")
def create_mcp_token(caller: WebUser, session: SessionDep) -> TokenOut:
    """Make a key for an AI assistant. It is shown once and cancels the previous one."""
    token = accounts.create_key(session, caller.user_id, "mcp")
    session.commit()
    return TokenOut(token=token)


# Generous, because the contest's tests may create many users at once.
@router.post("/eval/token", dependencies=[limit("eval_token", 60)])
def create_eval_token(body: EvalProfile, session: SessionDep) -> TokenOut:
    """Create a fresh test user with this profile and return their MCP bearer token."""
    user = accounts.create_eval_user(session, body)
    token = accounts.create_key(session, user.id, "mcp")
    session.commit()
    return TokenOut(token=token)


# --- Food ---


@router.get("/restaurants")
def search_restaurants(
    filters: Annotated[SearchFilters, Query()], person: Person, session: SessionDep
) -> SearchResult:
    return catalogue.search_restaurants(session, person, filters)


@router.get("/ideas")
def suggest(person: Person, session: SessionDep, readings: Annotated[Readings, Query()]) -> Ideas:
    """For an empty chat: dishes for this time and weather, and the user's usual."""
    city = person.city
    session.commit()  # gives the database connection back while we ask for the weather
    weather = readings.weather() or weather_in(city)
    return get_ideas(session, person, datetime.now(UTC), weather)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    person: Person,
    session: SessionDep,
    without_allergens: Annotated[WithoutAllergens, Query()] = [],  # noqa: B006 (never changed)
) -> Menu:
    return catalogue.get_menu(session, person, restaurant_id, without_allergens)


@router.get("/cart")
def view_cart(person: Person, session: SessionDep) -> CartOut:
    return cart.view_cart(session, person)


@router.post("/cart")
def add_to_cart(body: CartChange, person: Person, session: SessionDep) -> CartOut:
    """Set how many of a dish are in the cart. Zero removes it."""
    changed = cart.add_to_cart(session, person, body.dish_id, body.quantity, body.replace_cart)
    session.commit()
    return changed


@router.post("/orders/preview")
def preview_order(person: Person, session: SessionDep) -> Preview:
    preview = orders.preview_order(session, person)
    session.commit()
    return preview


@router.post("/orders")
def place_order(body: PlaceOrder, person: Person, session: SessionDep) -> PlaceResult:
    result = orders.place_order(session, person, body.confirmation_id)
    session.commit()
    return result


@router.get("/orders")
def list_orders(person: Person, session: SessionDep) -> list[OrderOut]:
    """The newest first: those on their way, and the past ones."""
    return orders.list_orders(session, person)


@router.get("/orders/latest")
def latest_order(person: Person, session: SessionDep) -> OrderOut | None:
    """Someone who never ordered gets null, not an error."""
    try:
        return orders.track_order(session, person)
    except NotFound:
        return None


@router.get("/orders/{order_id}")
def track_order(order_id: str, person: Person, session: SessionDep) -> OrderOut:
    return orders.track_order(session, person, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, person: Person, session: SessionDep) -> OrderOut:
    cancelled = orders.cancel_order(session, person, order_id)
    session.commit()
    return cancelled


# --- Helpers ---


def _log_in(session: Session, user: User, response: Response) -> ProfileOut:
    key = accounts.create_key(session, user.id, "web")
    session.commit()
    response.set_cookie(
        COOKIE,
        key,
        max_age=int(accounts.LOGIN_LASTS.total_seconds()),
        httponly=True,  # page scripts can't read it
        secure=True,  # https only
        samesite="strict",  # other websites can't use it
    )
    return _profile(session, user)


def _profile(session: Session, user: User) -> ProfileOut:
    profile = session.get_one(Profile, user.id)
    return ProfileOut(
        email=user.email,
        diet=profile.diet,
        allergens=profile.allergens,
        city=profile.city,
        address=profile.address,
        budget=profile.budget_rupees,
    )
