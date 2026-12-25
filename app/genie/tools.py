"""Genie's way into the shop: our own MCP server, with the user's own key.

Genie has no shortcut. It gets the same tools, checks and refusals as any other AI.
"""

import logging
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx2
from google.genai import types
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from mcp_types import TextContent

log = logging.getLogger(__name__)

WAIT_SECONDS = 30
NO_ANSWER = (
    "The shop didn't answer. It may still have done what you asked, so "
    "check view_cart and track_order before trying again."
)


class Tools:
    def __init__(self, client: Client, descriptions: list[types.FunctionDeclaration]) -> None:
        self._client = client
        self.descriptions = descriptions  # what the model reads when it picks a tool

    async def use(self, name: str, inputs: dict[str, Any]) -> dict[str, Any]:
        """Run one tool. A refusal or a mistake comes back as {"error": why}, so the model can
        read it and try something else."""
        try:
            result = await self._client.call_tool(name, inputs)
        except MCPError:
            log.exception("The tool %s gave no answer", name)
            return {"error": NO_ANSWER}
        if result.is_error or result.structured_content is None:
            words = " ".join(part.text for part in result.content if isinstance(part, TextContent))
            return {"error": words.removeprefix(f"Error executing tool {name}: ")}
        return dict(result.structured_content)


@asynccontextmanager
async def open_tools(our_address: str, key: str) -> AsyncGenerator[Tools]:
    """Connect as the user who owns this key."""
    headers = {"Authorization": f"Bearer {key}"}
    async with httpx2.AsyncClient(headers=headers, timeout=WAIT_SECONDS) as http:
        transport = streamable_http_client(
            f"{our_address}/mcp",
            http_client=http,
            # Otherwise one lost connection ends the whole chat instead of one call.
            keep_open_on_network_error=True,
        )
        async with Client(transport) as client:
            found = await client.list_tools()
            yield Tools(
                client,
                [
                    types.FunctionDeclaration(
                        name=tool.name,
                        description=tool.description,
                        parameters_json_schema=tool.input_schema,
                    )
                    for tool in found.tools
                ],
            )


def for_model(answer: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of a tool's answer without the user's address.

    The free Gemini plan lets Google keep what we send, and people there may read it. Ordering
    doesn't need the address: the shop has it, and the user sees it on their own screen.
    """
    copy: dict[str, Any] = {}
    for name, value in answer.items():
        if name == "delivery_address":
            copy[name] = "the address in the user's profile, shown on their screen"
        elif isinstance(value, Mapping):
            copy[name] = for_model(value)
        else:
            copy[name] = value
    return copy
