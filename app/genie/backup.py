"""A second model for when the main one has reached a limit of the free plan.

Each model has limits of its own: so many questions a minute, and so many a day.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import replace
from time import monotonic

from google.genai import types

from app.genie.model import Busy, Model, Reply, SendWords, UsedUp

log = logging.getLogger(__name__)

TRY_MAIN_AGAIN_AFTER = 3600.0  # seconds. Google starts a new day once in 24 hours.

ORDER_ANYWAY = (
    "You can still order with your own AI, like Claude: make a key for it on the Connect page."
)
BOTH_USED_UP = (
    "Both of Genie's AI models have used up their free answers for today. "
    f"Please come back tomorrow. {ORDER_ANYWAY}"
)


class ModelWithBackup:
    def __init__(
        self, main: Model, backup: Model, *, clock: Callable[[], float] = monotonic
    ) -> None:
        self._main = main
        self._backup = backup
        self._clock = clock
        self._main_rests_until: float | None = None

    async def ask(
        self,
        instructions: str,
        messages: Sequence[types.Content],
        tools: Sequence[types.FunctionDeclaration],
        on_words: SendWords,
    ) -> Reply:
        if self._main_rests_until is None or self._clock() >= self._main_rests_until:
            try:
                return await self._main.ask(instructions, messages, tools, on_words)
            except UsedUp:
                log.warning("The main model has used up its day. The backup takes over.")
                self._main_rests_until = self._clock() + TRY_MAIN_AGAIN_AFTER
            except Busy:
                log.info("The main model is busy this minute. The backup answers this one.")
        try:
            reply = await self._backup.ask(instructions, messages, tools, on_words)
        except UsedUp as problem:
            log.warning("The backup model has used up its day too.")
            raise UsedUp(BOTH_USED_UP) from problem
        return replace(reply, is_backup=True)
