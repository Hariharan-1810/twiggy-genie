"""Keeps instructions planted in restaurant descriptions away from AI assistants."""


def clean_description(raw: str, *, cuisine: str, city: str) -> tuple[str, bool]:
    """Return a safe description, and whether the original had anything else in it.

    We don't hunt for suspicious words, because new wording would slip past a word list.
    Instead we write the one sentence we expect ourselves. If the original says
    anything more, it is flagged and none of its text is kept.
    """
    expected = f"{cuisine} favourites in {city}, cooked fresh."
    return expected, raw != expected
