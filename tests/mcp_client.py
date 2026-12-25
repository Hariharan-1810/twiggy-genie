"""Talk to our MCP server the way an AI app does. Shared by the MCP tests and the trap tests."""

from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Literal

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import CallToolResult, TextContent
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session


@contextmanager
def saved(engine: Engine, fill: Callable[[Session], Any]) -> Generator[None]:
    """Really save some data, because the server can't see a test's unsaved work.

    Empty the tables afterwards, so other tests aren't affected.
    """
    with Session(engine) as session:
        fill(session)
        session.commit()
    try:
        yield
    finally:
        with engine.begin() as connection:
            connection.execute(text("truncate users, restaurants cascade"))


def new_token(server: str, **changes: Any) -> str:
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
    reply = httpx2.post(f"{server}/api/eval/token", json=profile | changes)
    return str(reply.json()["token"])


@asynccontextmanager
async def connect(
    server: str, token: str, mode: Literal["auto", "legacy"] = "auto"
) -> AsyncGenerator[Client]:
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers, timeout=30) as http:
        transport = streamable_http_client(f"{server}/mcp", http_client=http)
        async with Client(transport, mode=mode) as client:
            yield client


async def use(client: Client, tool: str, **inputs: Any) -> dict[str, Any]:
    """Call a tool that should work, and return its answer."""
    result = await client.call_tool(tool, inputs)
    assert not result.is_error, message(result)
    assert result.structured_content is not None
    answer: dict[str, Any] = result.structured_content
    return answer


async def refusal(client: Client, tool: str, **inputs: Any) -> str:
    """Call a tool that should say no, and return the words the AI reads."""
    result = await client.call_tool(tool, inputs)
    assert result.is_error, f"{tool} should have refused {inputs}"
    # A crash is an error too, but it gives no reason. It must not count as a refusal.
    start, _, reason = message(result).partition(": ")
    assert start == f"Error executing tool {tool}" and reason, f"{tool} crashed on {inputs}"
    return reason


def message(result: CallToolResult) -> str:
    return " ".join(part.text for part in result.content if isinstance(part, TextContent))
