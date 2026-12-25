"""Genie uses the shop through our real MCP server, with the user's own key."""

from collections.abc import Iterator

import httpx2
import pytest
from sqlalchemy import Engine, text

from app.genie.tools import for_model, open_tools
from tests.mcp_client import new_token, saved
from tests.shop import open_market


@pytest.fixture
def market(migrated_engine: Engine) -> Iterator[None]:
    with saved(migrated_engine, open_market):
        yield


@pytest.mark.anyio
async def test_genie_gets_the_same_8_tools_as_any_ai(server: str, market: None) -> None:
    async with open_tools(server, new_token(server)) as tools:
        names = {tool.name for tool in tools.descriptions}

        assert names == {
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order",
        }
        assert all(tool.description and tool.parameters_json_schema for tool in tools.descriptions)


@pytest.mark.anyio
async def test_a_tool_works_on_the_users_own_cart(server: str, market: None) -> None:
    async with open_tools(server, new_token(server)) as asha:
        added = await asha.use("add_to_cart", {"dish_id": "DOSA", "quantity": 2})
        assert added["total_rupees"] == 200

    async with open_tools(server, new_token(server)) as ravi:
        assert (await ravi.use("view_cart", {}))["total_rupees"] == 0


@pytest.mark.anyio
async def test_a_refusal_is_an_answer_the_ai_can_read(server: str, market: None) -> None:
    async with open_tools(server, new_token(server)) as tools:
        answer = await tools.use("add_to_cart", {"dish_id": "SATAY", "quantity": 1})

    assert list(answer) == ["error"]
    assert "peanut" in answer["error"]
    assert "Error executing" not in answer["error"]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("name", "inputs"),
    [
        ("delete_everything", {}),
        ("add_to_cart", {"dish_id": "DOSA", "quantity": "many"}),
        ("add_to_cart", {"dish_id": "DOSA", "quantity": 1, "discount": 100}),
        ("add_to_cart", {}),
    ],
)
async def test_the_ais_mistakes_do_not_crash_the_chat(
    server: str, market: None, name: str, inputs: dict[str, object]
) -> None:
    async with open_tools(server, new_token(server)) as tools:
        assert list(await tools.use(name, inputs)) == ["error"]
        assert (await tools.use("view_cart", {}))["total_rupees"] == 0


@pytest.mark.anyio
async def test_the_ai_never_gets_the_users_address(server: str, market: None) -> None:
    """Free Gemini chats may be read by people at Google. The user still sees the address."""
    async with open_tools(server, new_token(server)) as tools:
        await tools.use("add_to_cart", {"dish_id": "DOSA", "quantity": 1})
        preview = await tools.use("preview_order", {})
        placed = await tools.use("place_order", {"confirmation_id": preview["confirmation_id"]})

    address = preview["delivery_address"]
    assert address and placed["order"]["delivery_address"] == address
    assert address not in str(for_model(preview))
    assert address not in str(for_model(placed))
    assert for_model(preview)["confirmation_id"] == preview["confirmation_id"]
    assert preview["delivery_address"] == address, "the user's copy must not change"


@pytest.mark.anyio
@pytest.mark.parametrize("problem", [httpx2.ConnectError, httpx2.ReadTimeout])
async def test_a_lost_connection_does_not_end_the_chat(
    server: str,
    market: None,
    monkeypatch: pytest.MonkeyPatch,
    problem: type[httpx2.TransportError],
) -> None:
    """The order may have gone through before the line broke, so the AI must look first."""

    async def broken(self: object, request: httpx2.Request) -> httpx2.Response:
        raise problem("the line broke", request=request)

    async with open_tools(server, new_token(server)) as tools:
        with monkeypatch.context() as patch:
            patch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", broken)
            answer = await tools.use("place_order", {"confirmation_id": "any"})

        assert "check view_cart and track_order" in answer["error"]
        assert (await tools.use("view_cart", {}))["total_rupees"] == 0


@pytest.mark.anyio
async def test_logging_out_mid_chat_stops_the_tools(
    server: str, market: None, migrated_engine: Engine
) -> None:
    async with open_tools(server, new_token(server)) as tools:
        with migrated_engine.begin() as connection:
            connection.execute(text("delete from api_tokens"))

        assert list(await tools.use("view_cart", {})) == ["error"]


@pytest.mark.anyio
async def test_the_address_stays_hidden_when_tracking_and_cancelling(
    server: str, market: None
) -> None:
    async with open_tools(server, new_token(server)) as tools:
        await tools.use("add_to_cart", {"dish_id": "DOSA", "quantity": 1})
        preview = await tools.use("preview_order", {})
        await tools.use("place_order", {"confirmation_id": preview["confirmation_id"]})
        tracked = await tools.use("track_order", {})
        cancelled = await tools.use("cancel_order", {"order_id": tracked["order_id"]})

    address = preview["delivery_address"]
    for answer in (tracked, cancelled):
        assert answer["delivery_address"] == address
        assert address not in str(for_model(answer))
