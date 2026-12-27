"""Did the user really say yes? Code decides this, not the AI.

The shop can check that a cart was previewed, but it can't see the chat. Genie can, so before
every place_order it checks two things here: the user's latest message is a yes and nothing
more, and the preview was already on their screen when they wrote it.
"""

import re
from collections.abc import Mapping

LONGEST_YES = 60  # characters

# Each one means yes by itself, right after the question "Shall I place this order?".
_YES = (
    "yes|yeah|yep|yup|y|ok|okay|sure|fine|confirm|confirmed|i confirm|go ahead|go for it"
    "|proceed|do it|👍"
    "|order it|order this|place it|place order|place (?:the|this|my) order"
    "|thats fine|that is fine"
    "|haan|theek hai|thik hai|kar do|order kar do"
    "|हाँ|हां|ठीक है|कर दो|ऑर्डर कर दो"
)
# These may come along with a yes, but don't mean yes alone.
_POLITE = "please|thanks|thank you|now|ji|जी|looks good|all good|correct"
# Only after a yes. "That's ok, thanks" can be a polite no.
_AFTER = "that is|thats|it is|its|order|anyway|i want it|im sure|i am sure"

# "And" counts only before another yes. Behind "yes and", something may be missing.
_ONLY_A_YES = re.compile(
    rf"(?:(?:{_POLITE}) )*(?:{_YES})(?: (?:(?:and )?(?:{_YES})|{_POLITE}|{_AFTER}))*"
)
# The page puts this before words that it heard while Genie was speaking.
_OVER_GENIE = "… "
_SKIN_TONES = re.compile("[\U0001f3fb-\U0001f3ff]")


def is_yes(message: str) -> bool:
    """True only if the whole message is a yes. "Yes, but make it two" is a change, not a yes.

    An unknown word means no. Then Genie asks again, which is better than a wrong order.
    """
    if len(message) > LONGEST_YES:
        return False
    text = _SKIN_TONES.sub("", message.lower())
    text = re.sub("['\u2019]", "", text)  # both kinds of apostrophe
    words = re.sub(r"[.,!।\s]+", " ", text).strip()
    return _ONLY_A_YES.fullmatch(words) is not None


def is_yes_over_genie(message: str) -> bool:
    """A yes, but heard over Genie's voice. "Not ok" can sound like "ok" there, so it can't order.
    It is enough to ask once more."""
    return message.startswith(_OVER_GENIE) and is_yes(message.removeprefix(_OVER_GENIE))


def why_not_place(confirmation_id: str, waiting_id: str | None, message: str) -> str | None:
    """Why Genie must not call place_order now, in words for the AI. None means it may.

    waiting_id is the confirmation id from Genie's previous reply. An id made after the user's
    message can't be what they agreed to. That also covers the second question for big orders.
    """
    if confirmation_id != waiting_id:
        return (
            "Not ordered. The user hasn't answered this preview yet. "
            "Show them the cart, total and address, and wait for their reply."
        )
    if not is_yes(message):
        return (
            "Not ordered. The user's last message isn't a clear yes. "
            "Do what they asked. To ask them again, call preview_order again first."
        )
    return None


def waiting_id_in(answer: Mapping[str, object]) -> str | None:
    """The confirmation id in a tool's answer that now needs the user's yes, if there is one."""
    found = answer.get("confirmation_id") or answer.get("second_confirmation_id")
    return found if isinstance(found, str) else None
