"""Daily limits on asking the model, so one visitor can't use Genie up for everyone."""

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from google.genai import types
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.db import get_engine
from app.genie.backup import ORDER_ANYWAY
from app.genie.model import TRY_AGAIN, Model, ModelUnavailable, Reply, SendWords
from app.models import ModelCall

log = logging.getLogger(__name__)

A_DAY = timedelta(hours=24)
# Written down for a question that got no usable reply. Google counts those too.
FAILED = Reply(types.Content(), model="failed", input_tokens=0, output_tokens=0, seconds=0)


def record(session: Session, user_id: uuid.UUID, reply: Reply) -> None:
    session.add(
        ModelCall(
            user_id=user_id,
            model=reply.model,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            seconds=reply.seconds,
        )
    )
    session.flush()


def why_not_now(session: Session, user_id: uuid.UUID) -> str | None:
    """Why Genie must stop answering for now, in words for the user. None means carry on."""
    everyone, theirs = session.execute(
        select(
            func.count(),
            func.count().filter(ModelCall.user_id == user_id),
        ).where(ModelCall.created_at > datetime.now(UTC) - A_DAY)
    ).one()
    settings = get_settings()
    if theirs >= settings.genie_calls_per_user_per_day:
        return f"You've used up your Genie answers for today. {ORDER_ANYWAY}"
    if everyone >= settings.genie_calls_per_day:
        return f"Genie has used up today's answers for everyone. {ORDER_ANYWAY}"
    return None


def answers_left(session: Session) -> int:
    """How many more requests to the model our own limit allows today, for everyone."""
    used = session.scalar(
        select(func.count()).where(ModelCall.created_at > datetime.now(UTC) - A_DAY)
    )
    return max(0, get_settings().genie_calls_per_day - (used or 0))


class LimitedModel:
    """The model for one user. It checks the limits before every question and counts it after."""

    def __init__(self, model: Model, user_id: uuid.UUID, about_user: str = "") -> None:
        self._model = model
        self._user_id = user_id
        self._about_user = about_user  # goes behind the instructions
        self.backup_used: str | None = None  # the backup model's name, once it has answered

    async def ask(
        self,
        instructions: str,
        messages: Sequence[types.Content],
        tools: Sequence[types.FunctionDeclaration],
        on_words: SendWords,
    ) -> Reply:
        """Any failure becomes ModelUnavailable, so the loop can still end the turn properly."""
        try:
            reason = await run_in_threadpool(self._why_not_now)
            if reason:
                raise ModelUnavailable(reason)
            try:
                reply = await self._model.ask(
                    f"{instructions}\n{self._about_user}", messages, tools, on_words
                )
            except ModelUnavailable:
                await run_in_threadpool(self._record, FAILED)
                raise
            await run_in_threadpool(self._record, reply)
            if reply.is_backup:
                self.backup_used = reply.model
            return reply
        except ModelUnavailable:
            raise
        except Exception as error:
            log.exception("Asking the model failed for user %s", self._user_id)
            raise ModelUnavailable(TRY_AGAIN) from error

    def _why_not_now(self) -> str | None:
        with Session(get_engine()) as session:
            return why_not_now(session, self._user_id)

    def _record(self, reply: Reply) -> None:
        with Session(get_engine()) as session:
            record(session, self._user_id, reply)
            session.commit()
