"""Password hashing: correct, and safe for a small server."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from app import passwords
from app.passwords import hash_password, password_matches


def test_only_the_right_password_matches() -> None:
    stored = hash_password("correct horse")

    assert password_matches(stored, "correct horse")
    assert not password_matches(stored, "Correct horse")


def test_a_missing_account_never_matches_but_still_does_the_work(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checked: list[str] = []
    real = passwords._hasher

    class Watching:
        def verify(self, stored: str, password: str) -> Any:
            checked.append(stored)
            return real.verify(stored, password)

    monkeypatch.setattr(passwords, "_hasher", Watching())

    assert not password_matches(None, "anything")
    assert len(checked) == 1


def test_only_two_threads_ever_hash_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    # Each thread that hashes keeps 19 MiB. With 40 of them the server needs 814 MB
    # and has 512. Limiting only how many run at once did not help.
    threads: set[int] = set()

    class Slow:
        def hash(self, password: str) -> str:
            threads.add(threading.get_ident())
            time.sleep(0.02)
            return "hash"

    monkeypatch.setattr(passwords, "_hasher", Slow())
    with ThreadPoolExecutor(10) as pool:
        list(pool.map(hash_password, ["password"] * 10))

    assert len(threads) == 2
