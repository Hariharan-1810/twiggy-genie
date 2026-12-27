"""Limit how often one visitor can call the public routes, and one user the MCP tools.

The counts live in memory, which is enough for one server. They reset on a restart.
"""

import time
from collections import Counter
from collections.abc import Callable
from threading import Lock
from typing import Any

from fastapi import Depends, HTTPException, Request


class MinuteLimiter:
    """Counts calls in the current minute and forgets them when the next one starts."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self.counts: Counter[tuple[str, str]] = Counter()
        self._clock = clock
        self._minute = 0
        self._lock = Lock()

    def seconds_to_wait(self, action: str, visitor: str, per_minute: int) -> int:
        """Count this call. Return 0 if it may go ahead."""
        minute, seconds = divmod(int(self._clock()), 60)
        with self._lock:
            if minute != self._minute:
                self._minute = minute
                self.counts.clear()
            self.counts[action, visitor] += 1
            return 60 - seconds if self.counts[action, visitor] > per_minute else 0


limiter = MinuteLimiter()


def visitor_address(request: Request) -> str:
    """The visitor's IP address.

    On Render every request comes through Cloudflare, which overwrites this header.
    X-Forwarded-For isn't used, because visitors can put a fake address in it.
    """
    direct = request.client.host if request.client else "unknown"
    return request.headers.get("cf-connecting-ip", direct)


def too_many(wait: int) -> HTTPException:
    return HTTPException(
        429, f"Too many tries. Please wait {wait} seconds.", headers={"Retry-After": str(wait)}
    )


def limit(action: str, per_minute: int) -> Any:
    """A route dependency that answers 429 when a visitor calls too often."""

    def check(request: Request) -> None:
        wait = limiter.seconds_to_wait(action, visitor_address(request), per_minute)
        if wait:
            raise too_many(wait)

    return Depends(check)
