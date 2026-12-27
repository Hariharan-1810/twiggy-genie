"""When the main model can't answer, a backup does."""

from collections.abc import Sequence
from typing import Any

import pytest
from google.genai import types

from app.genie.backup import BOTH_USED_UP, TRY_MAIN_AGAIN_AFTER, ModelWithBackup
from app.genie.model import (
    DONE_FOR_TODAY,
    TOO_BUSY,
    TRY_AGAIN,
    Busy,
    ModelUnavailable,
    Reply,
    UsedUp,
)
from tests.fake_model import FakeModel, says

pytestmark = pytest.mark.anyio
CHAT: Sequence[types.Content] = [types.UserContent("hi")]


async def ask(model: ModelWithBackup) -> Reply:
    async def nobody(words: str) -> None:
        pass

    return await model.ask("", CHAT, [], nobody)


def words(reply: Reply) -> str:
    return "".join(part.text or "" for part in reply.message.parts or [])


async def test_the_main_model_answers_while_it_can() -> None:
    backup = FakeModel()

    reply = await ask(ModelWithBackup(FakeModel(says("main")), backup))

    assert (words(reply), reply.is_backup) == ("main", False)
    assert backup.seen == []


async def test_the_backup_gets_the_same_chat_when_the_day_is_used_up() -> None:
    backup = FakeModel(says("backup"))

    reply = await ask(ModelWithBackup(FakeModel(UsedUp(DONE_FOR_TODAY)), backup))

    assert (words(reply), reply.is_backup) == ("backup", True)
    assert backup.seen == [CHAT]


async def test_a_used_up_model_is_left_alone_for_a_while_and_then_tried_again() -> None:
    now = 0.0
    main = FakeModel(UsedUp(DONE_FOR_TODAY), says("main is back"))
    model = ModelWithBackup(main, FakeModel(says("b1"), says("b2")), clock=lambda: now)

    await ask(model)
    now = TRY_MAIN_AGAIN_AFTER - 1
    assert words(await ask(model)) == "b2"
    assert len(main.seen) == 1, "no wasted question"

    now = TRY_MAIN_AGAIN_AFTER
    assert words(await ask(model)) == "main is back"


async def test_a_busy_model_does_not_keep_the_user_waiting() -> None:
    """Many people in one minute: the backup answers now, and the main one the next time."""
    main = FakeModel(Busy(TOO_BUSY), says("main again"))
    model = ModelWithBackup(main, FakeModel(says("backup")))

    first, second = await ask(model), await ask(model)

    assert (words(first), first.is_backup) == ("backup", True)
    assert (words(second), second.is_backup) == ("main again", False)


async def test_both_used_up_says_so_and_how_to_order_anyway() -> None:
    model = ModelWithBackup(FakeModel(UsedUp("x")), FakeModel(UsedUp("y")))

    with pytest.raises(UsedUp) as problem:
        await ask(model)

    assert str(problem.value) == BOTH_USED_UP
    assert "your own AI" in BOTH_USED_UP
    assert "Connect page" in BOTH_USED_UP, "that is where the key is made"


async def test_the_backup_also_answers_when_the_main_model_breaks() -> None:
    main = FakeModel(ModelUnavailable(TRY_AGAIN), says("main is back"))
    model = ModelWithBackup(main, FakeModel(says("backup")))

    assert words(await ask(model)) == "backup"
    assert words(await ask(model)) == "main is back", "it may work again right away"


async def test_an_answer_that_breaks_in_the_middle_is_not_started_again() -> None:
    """The user has already read the first half. A second answer behind it would be nonsense."""

    class BreaksInTheMiddle(FakeModel):
        async def ask(self, instructions: Any, messages: Any, tools: Any, on_words: Any) -> Reply:
            await on_words("Here are 3 sp")
            raise ModelUnavailable(TRY_AGAIN)

    backup = FakeModel()
    with pytest.raises(ModelUnavailable, match=TRY_AGAIN):
        await ask(ModelWithBackup(BreaksInTheMiddle(), backup))
    assert backup.seen == []


async def test_when_both_break_the_user_is_asked_to_try_again() -> None:
    broken = ModelUnavailable(TRY_AGAIN)
    with pytest.raises(ModelUnavailable, match=TRY_AGAIN):
        await ask(ModelWithBackup(FakeModel(broken), FakeModel(broken)))
