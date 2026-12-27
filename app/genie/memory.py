"""What Genie remembers of a chat, so that "make it two" makes sense.

One row is one turn: the user's words, every tool call with its answer, and Genie's reply.
It is saved in one go at the end. A crash halfway leaves no half turn behind, which the model
would refuse to read.
"""

import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from google.genai import types
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.genie.yes_check import waiting_id_in
from app.models import ChatTurn

# Older turns are left out, because every message is sent to the model again on each call.
TURNS_REMEMBERED = 10
# In turns older than these, long answers are left out. The model can search again.
TURNS_IN_FULL = 5
LONG_ANSWERS = ("search_restaurants", "get_menu")


class Said(BaseModel):
    """One line of the chat, as the page shows it."""

    kind: Literal["user", "genie", "tool"]
    text: str  # for a tool, its name
    inputs: dict[str, Any] | None = None  # for a tool, what the model sent
    answer: dict[str, Any] | None = None  # and what our server answered


def save_turn(session: Session, user_id: uuid.UUID, messages: Sequence[types.Content]) -> int:
    """Save the turn and return its number.

    The messages are kept exactly as they are. The model refuses its own tool calls if the
    hidden signature that came with them is missing.
    """
    as_json = [message.model_dump(mode="json", exclude_none=True) for message in messages]
    turn = ChatTurn(user_id=user_id, messages=as_json)
    session.add(turn)
    session.flush()
    return turn.id


def latest_turn(session: Session, user_id: uuid.UUID) -> int:
    """The number of the newest saved turn, or 0 for an empty chat. Numbers are never reused."""
    newest = select(func.max(ChatTurn.id)).where(ChatTurn.user_id == user_id)
    return session.scalar(newest) or 0


def recent_messages(
    session: Session, user_id: uuid.UUID, *, in_full: bool = False
) -> list[types.Content]:
    """The latest turns, oldest first. For the model, long old answers are left out."""
    newest_first = session.scalars(
        select(ChatTurn.messages)
        .where(ChatTurn.user_id == user_id)
        .order_by(ChatTurn.id.desc())
        .limit(TURNS_REMEMBERED)
    ).all()
    recent: list[types.Content] = []
    for age, messages in reversed(list(enumerate(newest_first))):
        turn = [types.Content.model_validate(message) for message in messages]
        if age >= TURNS_IN_FULL and not in_full:
            _leave_out_long_answers(turn)
        recent += turn
    return recent


def _leave_out_long_answers(turn: Sequence[types.Content]) -> None:
    for message in turn:
        for part in message.parts or []:
            answer = part.function_response
            if answer and answer.name in LONG_ANSWERS:
                answer.response = {"note": "An old answer, left out. Search again if you need it."}


def forget(session: Session, user_id: uuid.UUID) -> None:
    """Start a new chat. The cart and past orders stay."""
    session.execute(delete(ChatTurn).where(ChatTurn.user_id == user_id))


def as_shown(messages: Sequence[types.Content]) -> list[Said]:
    """The chat in the order it happened, without the model's thoughts."""
    lines: list[Said] = []
    calls: dict[str | None, Said] = {}  # by id, to give each one its answer
    for message in messages:
        parts = message.parts or []
        # The model's words arrive in pieces, and are kept that way. They come before its tools.
        words = "".join(part.text for part in parts if part.text and not part.thought)
        if words:
            lines.append(Said(kind="user" if message.role == "user" else "genie", text=words))
        for part in parts:
            if call := part.function_call:
                calls[call.id] = Said(kind="tool", text=call.name or "", inputs=call.args or {})
                lines.append(calls[call.id])
            elif (answer := part.function_response) and answer.id in calls:
                calls[answer.id].answer = _without_address(answer.response or {})
    return lines


def _without_address(answer: Mapping[str, Any]) -> dict[str, Any]:
    """A saved answer only has a note for the model where the address was. See for_model."""
    return {
        name: _without_address(value) if isinstance(value, Mapping) else value
        for name, value in answer.items()
        if name != "delivery_address"
    }


def waiting_id(messages: Sequence[types.Content]) -> str | None:
    """The confirmation id shown in the latest turn, which the user's next words may accept."""
    for message in reversed(messages):
        for part in reversed(message.parts or []):
            if part.function_response:
                found = waiting_id_in(part.function_response.response or {})
                if found:
                    return found
            elif message.role == "user" and part.text:
                return None  # The turn starts here, and nothing in it was previewed.
    return None
