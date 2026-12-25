"""One chat message from start to finish: run the agent loop, report what happens, save the turn."""

import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator, Sequence
from typing import Any

from google.genai import types
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.db import get_engine
from app.genie import memory
from app.genie.loop import Send, run_turn
from app.genie.model import TRY_AGAIN, Model
from app.genie.tools import open_tools
from app.genie.usage import LimitedModel

log = logging.getLogger(__name__)

BUSY = "Genie is still answering your last message. Please wait a moment."

Event = tuple[str, Any]  # what happened, and the details for the page

# The answers being worked on. They live in memory, which is enough for one server.
_answering: dict[uuid.UUID, asyncio.Task[None]] = {}


def is_answering(user_id: uuid.UUID) -> bool:
    return user_id in _answering


async def answer(
    user_id: uuid.UUID, key: str, message: str, our_address: str, model: Model
) -> AsyncGenerator[Event]:
    """Everything that happens while Genie answers, as it happens.

    The work is a task of its own. If the user closes the page halfway, no order is cut off in
    the middle, and the whole chat is there when they come back.
    """
    if is_answering(user_id):
        yield "error", BUSY
        return
    events: asyncio.Queue[Event | None] = asyncio.Queue()

    async def send(kind: str, data: Any) -> None:
        await events.put((kind, data))

    async def work() -> None:
        try:
            await _take_turn(user_id, key, message, our_address, model, send)
        except Exception:
            log.exception("Genie failed to answer user %s", user_id)
            await send("error", TRY_AGAIN)
        finally:
            del _answering[user_id]
            await events.put(None)

    _answering[user_id] = asyncio.create_task(work())
    while event := await events.get():
        yield event


async def _take_turn(
    user_id: uuid.UUID, key: str, message: str, our_address: str, model: Model, send: Send
) -> None:
    history = await run_in_threadpool(_history, user_id)
    try:
        async with open_tools(our_address, key) as tools:
            turn = await run_turn(message, history, LimitedModel(model, user_id), tools, send)
    except Exception:
        # Still remember the message. It may be a "no" to the order that was just shown.
        log.exception("The tools broke for user %s", user_id)
        await send("error", TRY_AGAIN)
        turn = [types.UserContent(message), types.ModelContent(TRY_AGAIN)]
    await run_in_threadpool(_save, user_id, turn)


def _history(user_id: uuid.UUID) -> list[types.Content]:
    with Session(get_engine()) as session:
        return memory.recent_messages(session, user_id)


def _save(user_id: uuid.UUID, turn: Sequence[types.Content]) -> None:
    with Session(get_engine()) as session:
        memory.save_turn(session, user_id, turn)
        session.commit()
