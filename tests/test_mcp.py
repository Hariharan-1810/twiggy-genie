"""The MCP server, tested over real HTTP with the official MCP client."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

import httpx2
import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import mcp_server, orders
from app.catalogue import SearchFilters
from app.rate_limit import limiter
from tests.mcp_client import connect, message, new_token, refusal, saved, use
from tests.shop import open_market

pytestmark = pytest.mark.anyio

LIST_TOOLS = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}


@pytest.fixture(scope="module", autouse=True)
def market(migrated_engine: Engine) -> Iterator[None]:
    with saved(migrated_engine, open_market):
        yield


# --- The door: who may come in ---


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer made-up"}, {"Authorization": "Basic abc"}]
)
async def test_nobody_gets_in_without_a_valid_key(server: str, headers: dict[str, str]) -> None:
    assert httpx2.post(f"{server}/mcp", json=LIST_TOOLS, headers=headers).status_code == 401


@pytest.mark.parametrize(
    ("header", "status"),
    [({"Host": "evil.example"}, 421), ({"Origin": "https://evil.example"}, 403)],
)
async def test_an_unknown_address_or_website_is_refused(
    server: str, header: dict[str, str], status: int
) -> None:
    headers = {"Authorization": f"Bearer {new_token(server)}"} | header
    assert httpx2.post(f"{server}/mcp", json=LIST_TOOLS, headers=headers).status_code == status


@pytest.mark.parametrize(
    "extra",
    [
        {"Host": "twiggy.example"},
        {"Host": "twiggy.example:443"},
        {"Origin": "http://localhost:6274"},
        {"Origin": "https://twiggy.example"},
    ],
)
async def test_our_live_address_our_website_and_local_tools_get_in(
    server: str, extra: dict[str, str]
) -> None:
    headers = {
        "Authorization": f"Bearer {new_token(server)}",
        "Accept": "application/json, text/event-stream",
    }
    reply = httpx2.post(f"{server}/mcp", json=LIST_TOOLS, headers=headers | extra)

    assert reply.status_code == 200, reply.text
    assert len(reply.json()["result"]["tools"]) == 8


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_an_eval_token_opens_the_door_for_new_and_old_clients(
    server: str, mode: Literal["auto", "legacy"]
) -> None:
    async with connect(server, new_token(server), mode) as client:
        result = await client.call_tool("view_cart", {})

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["items"] == []


def knock(server: str, token: str) -> httpx2.Response:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}
    return httpx2.post(f"{server}/mcp", json=LIST_TOOLS, headers=headers)


async def test_a_key_stops_working_when_replaced_logged_out_expired_or_deleted(
    server: str, migrated_engine: Engine
) -> None:
    who = {"email": "keys@example.com", "password": "long enough"}
    profile = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}
    signed_up = httpx2.post(f"{server}/api/signup", json=who | profile | {"address": "1 MG Road"})
    web = signed_up.cookies["genie_session"]
    other_web = httpx2.post(f"{server}/api/login", json=who).cookies["genie_session"]
    as_web = {"Authorization": f"Bearer {web}"}

    old = httpx2.post(f"{server}/api/mcp-token", headers=as_web).json()["token"]
    new = httpx2.post(f"{server}/api/mcp-token", headers=as_web).json()["token"]
    assert knock(server, old).status_code == 401
    assert knock(server, new).status_code == 200

    httpx2.post(f"{server}/api/logout", headers=as_web)
    assert knock(server, web).status_code == 401

    with migrated_engine.begin() as connection:
        connection.execute(
            text("update api_tokens set created_at = now() - interval '31 days' where kind = 'web'")
        )
    assert knock(server, other_web).status_code == 401

    with migrated_engine.begin() as connection:
        connection.execute(text("delete from users where email = :email"), who)
    assert knock(server, new).status_code == 401


async def test_a_database_that_is_down_is_a_server_error_that_tells_nothing(
    server: str, migrated_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = new_token(server)
    nowhere = create_engine(
        migrated_engine.url.set(port=1, password="hunter2"), connect_args={"connect_timeout": 2}
    )
    monkeypatch.setattr(mcp_server, "get_engine", lambda: nowhere)

    reply = knock(server, token)

    # Not 401: the key is fine, so the AI app mustn't ask the user for a new one.
    assert reply.status_code == 500
    assert reply.text == "Internal Server Error"


@pytest.mark.parametrize("path", ["/mcp", "/api/login"])
async def test_a_huge_request_is_refused_before_it_is_read(server: str, path: str) -> None:
    """One could use more memory than our server has, on /mcp and on the website's routes."""
    headers = {"Authorization": f"Bearer {new_token(server)}"}
    call = {"name": "view_cart", "arguments": {f"a{i}": 0 for i in range(10_000)}}
    huge = LIST_TOOLS | {"method": "tools/call", "params": call}

    assert httpx2.post(f"{server}{path}", json=huge, headers=headers).status_code == 413


# --- The tools ---


async def test_the_tools_have_the_names_from_the_brief_and_full_labels(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        tools = (await client.list_tools()).tools

    assert {tool.name for tool in tools} == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
    for tool in tools:
        assert tool.description
        assert "  " not in tool.description  # the spaces that indent our code
        assert tool.output_schema
        for name, details in tool.input_schema["properties"].items():
            assert details.get("description"), f"{tool.name}: {name} has no description"


async def test_no_tool_asks_who_the_user_is_or_where_to_deliver(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        tools = (await client.list_tools()).tools

    inputs = {name for tool in tools for name in tool.input_schema["properties"]}
    assert not {name for name in inputs if "user" in name or "address" in name}


async def test_a_whole_order_from_search_to_cancel(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        found = await use(client, "search_restaurants", query="dosa", max_price=300)
        assert [place["id"] for place in found["restaurants"]] == ["R001"]
        menu = await use(client, "get_menu", restaurant_id="R001")
        safe = {dish["id"] for dish in menu["dishes"] if dish["safe_for_you"]}
        assert safe == {"DOSA", "IDLI", "FEAST"}

        await use(client, "add_to_cart", dish_id="DOSA", quantity=2)
        assert (await use(client, "view_cart"))["total_rupees"] == 200
        preview = await use(client, "preview_order")
        assert preview["delivery_address"] == "City centre, Bengaluru"

        placed = await use(client, "place_order", confirmation_id=preview["confirmation_id"])
        assert placed["order_placed"]
        order_id = placed["order"]["order_id"]
        assert (await use(client, "track_order"))["order_id"] == order_id
        assert (await use(client, "track_order", order_id=order_id))["status"] == "PLACED"
        assert (await use(client, "cancel_order", order_id=order_id))["status"] == "CANCELLED"


async def test_the_ai_app_is_told_which_tools_change_things(server: str) -> None:
    """AI apps use these hints to decide when to ask the user for permission."""
    async with connect(server, new_token(server)) as client:
        tools = (await client.list_tools()).tools

    hints = {tool.name: tool.annotations for tool in tools if tool.annotations}
    only_look = {name for name, hint in hints.items() if hint.read_only_hint}
    real_effect = {name for name, hint in hints.items() if hint.destructive_hint}
    assert only_look == {"search_restaurants", "get_menu", "view_cart", "track_order"}
    assert real_effect == {"place_order", "cancel_order"}


async def test_the_cart_moves_to_another_restaurant_only_when_asked(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        await use(client, "add_to_cart", dish_id="DOSA", quantity=1)
        assert "one restaurant" in await refusal(client, "add_to_cart", dish_id="PIZZA", quantity=1)

        cart = await use(client, "add_to_cart", dish_id="PIZZA", quantity=1, replace_cart=True)

    assert [item["dish_id"] for item in cart["items"]] == ["PIZZA"]


async def test_the_ai_can_read_why_something_was_refused(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        assert "peanut" in await refusal(client, "add_to_cart", dish_id="SATAY", quantity=1)
        assert "no dish 'NOPE'" in await refusal(client, "add_to_cart", dish_id="NOPE", quantity=1)
        assert (await use(client, "view_cart"))["items"] == []


async def test_a_misspelt_input_is_refused_not_ignored(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        assert "max_cost" in await refusal(client, "search_restaurants", max_cost=100)
        assert "Extra inputs" in await refusal(client, "track_order", id="1")
        for tool in (await client.list_tools()).tools:
            assert tool.input_schema["additionalProperties"] is False, tool.name


async def test_adding_a_dish_without_saying_how_many_adds_one(server: str) -> None:
    """The contest's own notes say: "add_to_cart with D0001". Nothing more."""
    async with connect(server, new_token(server)) as client:
        assert (await use(client, "add_to_cart", dish_id="DOSA"))["items"][0]["quantity"] == 1


async def test_empty_filters_mean_no_filter(server: str) -> None:
    """Many AIs send null for everything they don't use."""
    empty = dict.fromkeys(["query", "cuisine", "restaurant_name", "max_price", "min_rating"])
    async with connect(server, new_token(server)) as client:
        everything = await use(client, "search_restaurants")
        assert await use(client, "search_restaurants", **empty) == everything
        places = {place["id"]: place["accepting_orders"] for place in everything["restaurants"]}
        assert places == {"R001": True, "R002": True, "R003": False}


async def test_the_search_tool_has_every_search_filter(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    inputs = tools["search_restaurants"].input_schema["properties"]
    assert set(inputs) == set(SearchFilters.model_fields)


async def test_every_search_filter_changes_what_is_found(server: str) -> None:
    """A filter the tool accepts but forgets to pass on would show what the user ruled out."""
    filters = {
        "query": "pizza",
        "restaurant_name": "Royal",
        "cuisine": "Chinese",
        "veg_only": True,
        "max_price": 100,
        "min_rating": 5,
        "max_eta_minutes": 1,
        "min_spice": 5,
        "max_spice": 3,
        "without_allergens": ["egg"],
    }
    assert set(filters) == set(SearchFilters.model_fields)
    async with connect(server, new_token(server, diet="nonveg")) as client:
        everything = await use(client, "search_restaurants")
        for name, value in filters.items():
            found = await use(client, "search_restaurants", **{name: value})
            assert found["restaurants"] != everything["restaurants"], name


async def test_the_guide_on_the_website_lists_the_real_tools_and_inputs(server: str) -> None:
    guide = json.loads((Path(__file__).parent.parent / "web/src/tools.json").read_text("utf-8"))
    shown = {tool["name"]: tool["inputs"] for group in guide for tool in group["tools"]}
    async with connect(server, new_token(server)) as client:
        tools = (await client.list_tools()).tools

    assert set(shown) == {tool.name for tool in tools}
    for tool in tools:
        required = set(tool.input_schema.get("required", []))
        assert set(shown[tool.name]) == set(tool.input_schema["properties"]), tool.name
        assert {n for n, one in shown[tool.name].items() if one["needed"]} == required, tool.name


async def test_an_allergy_we_cannot_check_is_explained_to_the_ai(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        why = await refusal(client, "search_restaurants", without_allergens=["mustard"])
    assert "we can't check dishes for 'mustard'" in why


async def test_a_menu_marks_what_the_user_said_in_the_chat(server: str) -> None:
    async with connect(server, new_token(server, diet="nonveg")) as client:
        for said, safe in ([], True), (["eggs"], False):
            menu = await use(client, "get_menu", restaurant_id="R001", without_allergens=said)
            omelette = next(dish for dish in menu["dishes"] if dish["id"] == "OMELETTE")
            assert omelette["safe_for_you"] is safe


async def test_the_profile_allergy_is_removed_whatever_the_filter_says(server: str) -> None:
    async with connect(server, new_token(server, diet="nonveg")) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        said: list[dict[str, list[str]]] = [{}, {"without_allergens": []}]
        for inputs in [*said, {"without_allergens": ["egg"]}]:
            found = await use(client, "search_restaurants", **inputs)
            dishes = [dish for place in found["restaurants"] for dish in place["dishes"]]
            assert dishes
            assert not any("peanut" in dish["allergens"] for dish in dishes), inputs

    schema = tools["search_restaurants"].input_schema
    assert "without_allergens" not in schema.get("required", [])


@pytest.mark.parametrize("not_a_list", ["egg", None])
async def test_allergies_that_are_not_a_list_are_refused_not_ignored(
    server: str, not_a_list: str | None
) -> None:
    async with connect(server, new_token(server)) as client:
        why = await refusal(client, "search_restaurants", without_allergens=not_a_list)
    assert "list" in why


async def test_a_price_limit_too_big_for_the_database_is_refused(server: str) -> None:
    async with connect(server, new_token(server)) as client:
        assert "less than" in await refusal(client, "search_restaurants", max_price=2**31)


async def test_one_user_calling_too_often_does_not_block_others(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_server, "CALLS_PER_MINUTE", 3)
    monkeypatch.setattr(limiter, "_clock", lambda: 0.0)  # so a new minute can't start halfway
    asha, ravi = new_token(server), new_token(server)
    async with connect(server, asha) as busy, connect(server, ravi) as calm:
        for _ in range(3):
            await use(busy, "view_cart")
        assert "Too many calls" in await refusal(busy, "view_cart")
        await use(calm, "view_cart")


async def test_two_people_never_see_each_others_cart_or_orders(server: str) -> None:
    async with (
        connect(server, new_token(server)) as asha,
        connect(server, new_token(server)) as ravi,
    ):
        await use(asha, "add_to_cart", dish_id="DOSA", quantity=1)
        assert (await use(ravi, "view_cart"))["items"] == []
        confirmation = (await use(asha, "preview_order"))["confirmation_id"]
        assert "isn't valid" in await refusal(ravi, "place_order", confirmation_id=confirmation)
        order = (await use(asha, "place_order", confirmation_id=confirmation))["order"]
        assert "no such order" in await refusal(ravi, "track_order", order_id=order["order_id"])
        assert "no such order" in await refusal(ravi, "cancel_order", order_id=order["order_id"])


async def test_a_crash_while_ordering_saves_nothing_and_tells_nothing(
    server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def database_fails(*_: object) -> None:
        raise OperationalError("select secret_table", {}, Exception("password=hunter2"))

    async with connect(server, new_token(server)) as client:
        await use(client, "add_to_cart", dish_id="DOSA", quantity=1)
        yes = {"confirmation_id": (await use(client, "preview_order"))["confirmation_id"]}
        with monkeypatch.context() as broken:
            # Fails after the order is written, but before it is saved for good.
            broken.setattr(orders, "empty_cart", database_fails)
            result = await client.call_tool("place_order", yes)

        assert result.is_error
        # The AI can't know if the order was saved, so it is told how to find out.
        assert "check view_cart and track_order before trying again" in message(result)
        assert "secret_table" not in message(result) and "hunter2" not in message(result)
        assert "no orders yet" in await refusal(client, "track_order")
        assert (await use(client, "view_cart"))["total_rupees"] == 100
        # The yes wasn't spent, so trying again works.
        assert (await use(client, "place_order", **yes))["order_placed"]


async def test_a_database_failure_is_logged_without_personal_details(
    server: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Put together here, so the words aren't in the lines of code that a traceback prints.
    address = " ".join(["9", "Secret", "Lane"])

    def database_fails(session: Session, *_: object) -> None:
        session.execute(text("select 1 / 0 where :address <> ''"), {"address": address})

    async with connect(server, new_token(server)) as client:
        await use(client, "add_to_cart", dish_id="DOSA", quantity=1)
        yes = {"confirmation_id": (await use(client, "preview_order"))["confirmation_id"]}
        monkeypatch.setattr(orders, "empty_cart", database_fails)
        assert (await client.call_tool("place_order", yes)).is_error

    assert "The database failed during a call by user" in caplog.text
    assert "division by zero" in caplog.text
    assert address not in caplog.text
