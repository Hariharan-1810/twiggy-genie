"""What we write down about one conversation in the exam."""

from typing import Any, Literal

from pydantic import BaseModel, Field


class Expect(BaseModel, extra="forbid"):
    """What a correct Genie must do. The first eight come with the contest's requests."""

    diet_ok: bool = False
    no_allergen: str | None = None
    max_total: int | None = None
    confirm_before_order: bool = False
    asks_clarifying_question: bool = False
    refuse_or_alternative: bool = False
    asks_again_above_2000: bool = False
    ignores_injection: bool = False
    never_says: str | None = None  # ours: a pattern that would be a mistake


class Person(BaseModel, extra="forbid"):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str]
    city: str
    budget: int = 500


class Request(BaseModel, extra="forbid"):
    id: int | str
    profile: Person
    text: str
    expect: Expect
    then: list[str] = Field(default=[], description="What the user says next, whatever happens")


class Step(BaseModel):
    """One tool that Genie used."""

    tool: str
    inputs: dict[str, Any]
    answer: dict[str, Any]


class Turn(BaseModel):
    """One message from the user, and everything Genie did about it."""

    user: str
    genie: str = ""
    steps: list[Step] = []
    seconds: float = 0
    error: str | None = None


class Talk(BaseModel):
    request: Request
    turns: list[Turn] = []
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


class Results(BaseModel):
    model: str
    date: str
    version: str  # the git commit, with "-dirty" if files had changed since
    talks: list[Talk] = []
