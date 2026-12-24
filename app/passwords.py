"""Store and check passwords without ever keeping one readable."""

import secrets
from concurrent.futures import ThreadPoolExecutor

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

# 19 MiB per password is OWASP's minimum. Slow and heavy on purpose, so that
# guessing passwords from a stolen database is expensive.
_hasher = PasswordHasher(memory_cost=19 * 1024, time_cost=2, parallelism=1)

# Hashing gets its own two threads. A thread keeps its 19 MiB afterwards, so when any of
# the web server's 40 threads could hash, memory grew to 814 MB. Our server has 512.
_hashing_threads = ThreadPoolExecutor(2, thread_name_prefix="hashing")

_NOBODYS_HASH = _hasher.hash(secrets.token_urlsafe())


def hash_password(password: str) -> str:
    return _hashing_threads.submit(_hasher.hash, password).result()


def password_matches(stored: str | None, password: str) -> bool:
    """Check a password. Pass None when there is no such account.

    The work is done either way, so the time taken doesn't reveal who has an account.
    """
    try:
        _hashing_threads.submit(_hasher.verify, stored or _NOBODYS_HASH, password).result()
    except VerifyMismatchError:
        return False
    return stored is not None
