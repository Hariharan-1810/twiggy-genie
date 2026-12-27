"""What Genie remembers of a chat. Without it, "make it two" means nothing."""

import uuid

from google.genai import types
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.genie import memory
from app.genie.tools import for_model
from app.models import ChatTurn, User
from tests.test_models import add


def make_user(db: Session) -> uuid.UUID:
    user = User(is_eval=True)
    add(db, user)
    return user.id


def said(words: str) -> types.Content:
    return types.Content(role="user", parts=[types.Part(text=words)])


def turn(words: str, answer: dict[str, object] | None = None) -> list[types.Content]:
    """One full turn: the user's words, a tool call, its answer and Genie's reply."""
    call = types.FunctionCall(id="c1", name="view_cart", args={})
    result = types.FunctionResponse(id="c1", name="view_cart", response=answer or {"items": []})
    return [
        said(words),
        types.Content(
            role="model", parts=[types.Part(function_call=call, thought_signature=b"\x00\xffsig")]
        ),
        types.Content(role="user", parts=[types.Part(function_response=result)]),
        types.Content(role="model", parts=[types.Part(text=f"About {words}")]),
    ]


def test_a_turn_comes_back_exactly_as_it_was(db: Session) -> None:
    """Gemini refuses a tool call that comes back without its hidden signature."""
    user = make_user(db)
    memory.save_turn(db, user, turn("two dosas"))

    assert memory.recent_messages(db, user) == turn("two dosas")


def test_turns_come_back_oldest_first(db: Session) -> None:
    user = make_user(db)
    memory.save_turn(db, user, turn("first"))
    memory.save_turn(db, user, turn("second"))

    assert memory.recent_messages(db, user) == turn("first") + turn("second")


def test_only_the_latest_turns_are_sent_to_the_model(db: Session) -> None:
    user = make_user(db)
    for number in range(memory.TURNS_REMEMBERED + 2):
        memory.save_turn(db, user, turn(f"message {number}"))

    messages = memory.recent_messages(db, user)

    assert messages[0] == said("message 2")
    assert len(messages) == memory.TURNS_REMEMBERED * 4


def test_nobody_sees_or_clears_another_users_chat(db: Session) -> None:
    asha, ravi = make_user(db), make_user(db)
    memory.save_turn(db, asha, turn("private"))

    assert memory.recent_messages(db, ravi) == []
    memory.forget(db, ravi)
    assert memory.recent_messages(db, asha) == turn("private")


def test_a_new_chat_starts_empty(db: Session) -> None:
    user = make_user(db)
    memory.save_turn(db, user, turn("old"))

    memory.forget(db, user)

    assert memory.recent_messages(db, user) == []


def test_the_chat_is_deleted_with_its_user(db: Session) -> None:
    user = make_user(db)
    memory.save_turn(db, user, turn("hello"))

    db.delete(db.get_one(User, user))
    db.flush()

    assert db.scalar(select(func.count()).select_from(ChatTurn)) == 0


def test_the_waiting_id_comes_from_the_latest_turn(db: Session) -> None:
    messages = turn("dosa", {"confirmation_id": "old"}) + turn("two", {"confirmation_id": "new"})

    assert memory.waiting_id(messages) == "new"


def test_a_yes_later_in_the_chat_does_not_count_for_an_older_preview() -> None:
    """After "how long will it take?", a yes may answer some other question."""
    messages = turn("dosa", {"confirmation_id": "old"}) + turn("how long?", {"minutes": 30})

    assert memory.waiting_id(messages) is None


def test_the_second_id_replaces_the_first_in_the_same_turn() -> None:
    first = turn("order a feast", {"confirmation_id": "one"})[:-1]
    second = turn("ignored", {"order_placed": False, "second_confirmation_id": "two"})[1:]

    assert memory.waiting_id(first + second) == "two"


def test_no_id_is_waiting_in_an_empty_chat() -> None:
    assert memory.waiting_id([]) is None


def test_a_reply_that_came_in_pieces_is_shown_as_one() -> None:
    """The model streams its words, and each piece is kept as it came."""
    pieces = [types.Part(text="Two do"), types.Part(text="sas."), types.Part(text="")]
    shown = memory.as_shown([said("two"), types.Content(role="model", parts=pieces)])
    assert [(line.kind, line.text) for line in shown] == [("user", "two"), ("genie", "Two dosas.")]


def test_the_models_thoughts_are_not_shown() -> None:
    parts = [types.Part(text="Hmm, is it veg?", thought=True), types.Part(text="Yes, it is.")]
    shown = memory.as_shown([types.Content(role="model", parts=parts)])
    assert [line.text for line in shown] == ["Yes, it is."]


def test_words_before_a_tool_are_shown_before_it() -> None:
    call = types.FunctionCall(name="view_cart", args={})
    parts = [types.Part(text="Let me check."), types.Part(function_call=call)]
    shown = memory.as_shown([types.Content(role="model", parts=parts)])
    assert [line.kind for line in shown] == ["genie", "tool"]


def test_a_tool_is_shown_with_what_was_sent_and_answered() -> None:
    """So a reload keeps the details, the dish cards and the order that waits for a yes."""
    calls = [
        types.FunctionCall(id=dish, name="add_to_cart", args={"dish_id": dish}) for dish in "AB"
    ]
    answers = [
        types.FunctionResponse(id="B", name="add_to_cart", response={"error": "Not added."}),
        types.FunctionResponse(id="A", name="add_to_cart", response={"total_rupees": 100}),
    ]
    first, second = memory.as_shown(
        [
            types.Content(role="model", parts=[types.Part(function_call=call) for call in calls]),
            types.Content(role="user", parts=[types.Part(function_response=a) for a in answers]),
        ]
    )

    assert (first.inputs, first.answer) == ({"dish_id": "A"}, {"total_rupees": 100})
    assert (second.inputs, second.answer) == ({"dish_id": "B"}, {"error": "Not added."})


def test_the_note_that_hides_the_address_from_the_ai_is_not_shown_to_people() -> None:
    placed = {"order": {"delivery_address": "12 MG Road", "total_rupees": 100}}
    call = types.FunctionCall(id="A", name="place_order", args={})
    kept = types.FunctionResponse(id="A", name="place_order", response=for_model(placed))
    (shown,) = memory.as_shown(
        [
            types.Content(role="model", parts=[types.Part(function_call=call)]),
            types.Content(role="user", parts=[types.Part(function_response=kept)]),
        ]
    )
    assert shown.answer == {"order": {"total_rupees": 100}}


def test_long_answers_of_older_turns_are_left_out(db: Session) -> None:
    """Everything is sent again on every call. Old menus would fill the free minute's tokens."""
    user = make_user(db)
    call = types.FunctionCall(id="s1", name="search_restaurants", args={"query": "dosa"})
    found = types.FunctionResponse(id="s1", name="search_restaurants", response={"dish": "DOSA"})
    search = [
        types.Content(role="model", parts=[types.Part(function_call=call, thought_signature=b"s")]),
        types.Content(role="user", parts=[types.Part(function_response=found)]),
    ]
    for _ in range(memory.TURNS_IN_FULL + 1):
        full = turn("a dosa")
        memory.save_turn(db, user, [full[0], *search, *full[1:]])

    messages = memory.recent_messages(db, user)
    assert "DOSA" in str(memory.recent_messages(db, user, in_full=True)[:6]), "the page shows it"
    oldest, newer = messages[:6], messages[6:]

    assert "DOSA" not in str(oldest)
    assert "items" in str(oldest), "short answers, like the cart, stay"
    assert str(newer).count("'dish': 'DOSA'") == memory.TURNS_IN_FULL
    assert oldest[1] == search[0], "the model's own messages stay exactly as they were"
    assert oldest[2].parts is not None
    assert oldest[2].parts[0].function_response is not None
    assert oldest[2].parts[0].function_response.id == "s1"
