"""
ratelimit.py

A small in-memory rate limiter: "at most N calls per minute for each key".

HOW IT WORKS (sliding window log)
For each key we keep the times of its recent calls. On a new call we drop the
times older than the window, then count what is left. If that is already N,
the call is refused and we say how long until the oldest one expires.

WHY IN MEMORY
The API runs as ONE small process (Render free tier, 512 MB). A dict is the
simplest thing that is correct there, and it costs almost nothing: one
timestamp per recent call. The honest limit: counts are per process, so with
several instances each would allow N. At that point this class would be
replaced by a shared store such as Redis; nothing else would need to change.
"""

import math
import threading
import time
from collections import deque


class RateLimiter:
    def __init__(self, window_seconds: float = 60.0, max_keys: int = 10_000):
        self.window = window_seconds
        self.max_keys = max_keys
        self._calls: dict = {}          # key -> deque of call times
        self._lock = threading.Lock()   # requests run on several threads

    def check(self, key: str, limit: int, now: float = None) -> tuple:
        """
        Record a call for `key` if it is within `limit`.
        Returns (allowed, remaining, retry_after_seconds).
        """
        # monotonic() cannot jump backwards if the server clock is adjusted.
        now = time.monotonic() if now is None else now
        cutoff = now - self.window
        with self._lock:
            calls = self._calls.get(key)
            if calls is None:
                if len(self._calls) >= self.max_keys:
                    self._forget_idle_keys(cutoff)
                calls = self._calls[key] = deque()
            while calls and calls[0] <= cutoff:
                calls.popleft()
            if len(calls) >= limit:
                retry_after = max(1, math.ceil(calls[0] + self.window - now))
                return False, 0, retry_after
            calls.append(now)
            return True, limit - len(calls), 0

    def _forget_idle_keys(self, cutoff: float) -> None:
        """Bound memory: drop keys with no call inside the window."""
        idle = [k for k, calls in self._calls.items() if not calls or calls[-1] <= cutoff]
        for k in idle:
            del self._calls[k]

    def reset(self) -> None:
        with self._lock:
            self._calls.clear()
