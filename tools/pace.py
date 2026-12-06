"""Pacing for rate-limited services: request starts spaced out across threads, and a pause when the service asks."""
from __future__ import annotations

import threading
import time


class Pacer:
    """At most one request start every `gap` seconds (across threads); `hold` pushes the next start back."""

    def __init__(self, gap: float, sleep=time.sleep, clock=time.monotonic):
        self.gap, self.sleep, self.clock = gap, sleep, clock
        self._lock = threading.Lock()
        self._next = float("-inf")

    def wait(self, limit: float | None = None) -> bool:
        """Sleep until a request may start and claim that start. False, without sleeping, when that is more than
        `limit` seconds away (the service asked for a long pause)."""
        with self._lock:
            delay = self._next - self.clock()
            if limit is not None and delay > limit:
                return False
            if delay > 0:
                self.sleep(delay)
            self._next = self.clock() + self.gap
            return True

    def hold(self, seconds: float) -> None:
        """No request starts for the next `seconds` seconds."""
        with self._lock:
            self._next = max(self._next, self.clock() + seconds)
