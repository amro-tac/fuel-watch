"""A small in-memory throttle for the login endpoint.

Deliberately dependency-free and deliberately modest about what it is.
It holds counters in the process, so it protects one worker; run several
and each gets its own allowance. For a yard with a handful of staff that
is enough, and it turns unlimited password guessing into eight tries per
five minutes. If this ever faces the open internet behind more than one
worker, put a real limiter at the reverse proxy — this is a floor, not a
ceiling.

Counted on two keys at once: the client address, so one host can't work
through a list of accounts, and the email, so a botnet can't work through
one account from many hosts.
"""

import time
from collections import defaultdict

from app.config import settings


class RateLimiter:
    def __init__(self) -> None:
        self._attempts: dict[str, list[float]] = defaultdict(list)
        self._locked_until: dict[str, float] = {}

    def _prune(self, key: str, now: float) -> None:
        window = now - settings.LOGIN_WINDOW_SECONDS
        self._attempts[key] = [t for t in self._attempts[key] if t > window]

    def retry_after(self, keys: list[str]) -> int | None:
        """Seconds the caller must wait, or None if it may proceed."""
        now = time.time()
        waits = [
            int(self._locked_until[k] - now)
            for k in keys
            if self._locked_until.get(k, 0) > now
        ]
        return max(waits) if waits else None

    def record_failure(self, keys: list[str]) -> None:
        now = time.time()
        for key in keys:
            self._prune(key, now)
            self._attempts[key].append(now)
            if len(self._attempts[key]) >= settings.LOGIN_MAX_ATTEMPTS:
                self._locked_until[key] = now + settings.LOGIN_LOCKOUT_SECONDS
                self._attempts[key].clear()

    def record_success(self, keys: list[str]) -> None:
        for key in keys:
            self._attempts.pop(key, None)
            self._locked_until.pop(key, None)

    def reset(self) -> None:
        self._attempts.clear()
        self._locked_until.clear()


login_limiter = RateLimiter()
