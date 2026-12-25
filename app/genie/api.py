"""The web addresses the chat page calls."""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import AfterValidator, BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.api import Key, SessionDep, WebUser
from app.genie import chat, memory
from app.genie.model import Model
from app.profile import one_line, refuse_unstorable
from app.rate_limit import limit

router = APIRouter(prefix="/api/chat")


class Message(BaseModel):
    message: Annotated[
        str,
        AfterValidator(one_line),
        AfterValidator(refuse_unstorable),
        Field(min_length=1, max_length=1000),
    ]


def the_model(request: Request) -> Model:
    model: Model | None = request.app.state.genie_model
    if model is None:
        raise HTTPException(503, "Genie isn't connected to an AI model on this server.")
    return model


@router.post("", response_class=EventSourceResponse, dependencies=[limit("chat", 20)])
async def send_message(
    body: Message,
    caller: WebUser,
    key: Key,
    model: Annotated[Model, Depends(the_model)],
    session: SessionDep,
    request: Request,
) -> AsyncGenerator[ServerSentEvent]:
    """Genie's answer, live: words, tool_started, tool_finished, maybe an error, then done."""
    user_id = caller.user_id
    # Give the database connection back now. There are only a few, and an answer takes a while.
    await run_in_threadpool(session.close)
    # Genie calls /mcp on this same server, so it needs our own port.
    our_address = f"http://127.0.0.1:{request.scope['server'][1]}"
    async for kind, data in chat.answer(user_id, key or "", body.message, our_address, model):
        yield ServerSentEvent(event=kind, data=data)
    yield ServerSentEvent(event="done", data={})


@router.get("")
def past_chat(caller: WebUser, session: SessionDep) -> list[memory.Said]:
    """What Genie remembers of the chat, so the page can show it again."""
    return memory.as_shown(memory.recent_messages(session, caller.user_id))


@router.delete("", status_code=204)
def start_a_new_chat(caller: WebUser, session: SessionDep) -> None:
    if chat.is_answering(caller.user_id):
        raise HTTPException(409, chat.BUSY)  # Its answer would come back when it is saved.
    memory.forget(session, caller.user_id)
    session.commit()
