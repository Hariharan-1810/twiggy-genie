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
from app.genie.instructions import about_the_usual
from app.genie.loop import Send, run_turn
from app.genie.model import TRY_AGAIN, Model
from app.genie.tools import open_tools
from app.genie.usage import LimitedModel
from app.genie.yes_check import is_yes_over_genie
from app.ideas import usual_of
from app.models import Profile

log = logging.getLogger(__name__)

BUSY = "Genie is still answering your last message. Please wait a moment."

MOVED_ON = (
    "This chat went on in another window, or while you were offline, so I did nothing yet. "
    "Here is the latest. Please check it and answer again."
)

# Short, because it is read aloud, and people start to answer before a long question is over.
ASK_AGAIN = "Shall I order it?"

Event = tuple[str, Any]  # what happened, and the details for the page

# The answers being worked on. They live in memory, which is enough for one server.
_answering: dict[uuid.UUID, asyncio.Task[None]] = {}


def is_answering(user_id: uuid.UUID) -> bool:
    return user_id in _answering


async def answer(
    user_id: uuid.UUID, key: str, message: str, seen_turn: int, our_address: str, model: Model
) -> AsyncGenerator[Event]:
    """Everything that happens while Genie answers, as it happens.

    seen_turn is the last turn on the user's screen. If the chat has a newer one, Genie does
    nothing: a "yes" would be an answer to something the user hasn't seen.

    The work is a task of its own. If the user closes the page halfway, no order is cut off in
    the middle, and the whole chat is there when they come back.
    """
    if is_answering(user_id):
        yield "error", BUSY
        yield "done", {}
        return
    events: asyncio.Queue[Event | None] = asyncio.Queue()

    async def send(kind: str, data: Any) -> None:
        await events.put((kind, data))

    async def work() -> None:
        done: dict[str, Any] = {}
        try:
            done = await _take_turn(user_id, key, message, seen_turn, our_address, model, send)
        except Exception:
            log.exception("Genie failed to answer user %s", user_id)
            await send("error", TRY_AGAIN)
        finally:
            del _answering[user_id]
            await send("done", done)
            await events.put(None)

    _answering[user_id] = asyncio.create_task(work())
    while event := await events.get():
        yield event


async def _take_turn(
    user_id: uuid.UUID,
    key: str,
    message: str,
    seen_turn: int,
    our_address: str,
    model: Model,
    send: Send,
) -> dict[str, Any]:
    """Returns what the page must know at the end: the turn's number, any backup model, and
    whether the last preview still waits for a yes."""
    latest, history = await run_in_threadpool(_chat_so_far, user_id)
    if latest != seen_turn:
        await send("moved_on", MOVED_ON)
        return {}
    if is_yes_over_genie(message) and memory.waiting_id(history):
        # Nothing is saved, so the preview stays the latest one and a clear yes can still accept it.
        await send("words", ASK_AGAIN)
        return {"latest_turn": latest, "asks_again": True}
    limited = LimitedModel(model, user_id, await run_in_threadpool(_about_user, user_id))
    try:
        async with open_tools(our_address, key) as tools:
            turn = await run_turn(message, history, limited, tools, send)
    except Exception:
        # Still remember the message. It may be a "no" to the order that was just shown.
        log.exception("The tools broke for user %s", user_id)
        await send("error", TRY_AGAIN)
        turn = [types.UserContent(message), types.ModelContent(TRY_AGAIN)]
    done: dict[str, Any] = {"latest_turn": await run_in_threadpool(_save, user_id, turn)}
    if limited.backup_used:
        done["backup_model"] = limited.backup_used
    return done


def _chat_so_far(user_id: uuid.UUID) -> tuple[int, list[types.Content]]:
    with Session(get_engine()) as session:
        return memory.latest_turn(session, user_id), memory.recent_messages(session, user_id)


def _about_user(user_id: uuid.UUID) -> str:
    with Session(get_engine()) as session:
        return about_the_usual(usual_of(session, session.get_one(Profile, user_id)))


def _save(user_id: uuid.UUID, turn: Sequence[types.Content]) -> int:
    with Session(get_engine()) as session:
        number = memory.save_turn(session, user_id, turn)
        session.commit()
        return number
