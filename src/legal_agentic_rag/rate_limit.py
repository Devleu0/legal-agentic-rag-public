"""Requests per client per minute, for the endpoints that call OpenAI.

One question costs three to five model calls (rewording, embedding, source check,
answer, one rewrite), so an open server can run up a bill. CORS only stops other
sites' pages, not scripts. This is an in-process sliding window: enough for one
API process; behind several, limit at the proxy instead.
"""

import threading
import time
from collections import deque

WINDOW_SECONDS = 60.0


class RateLimiter:
    def __init__(self, per_minute: int):
        """per_minute <= 0 allows everything."""
        self.per_minute = per_minute
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, client: str, now: float | None = None) -> bool:
        if self.per_minute <= 0:
            return True
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits.setdefault(client, deque())
            while hits and hits[0] <= now - WINDOW_SECONDS:
                hits.popleft()
            if len(hits) >= self.per_minute:
                return False
            hits.append(now)
            # Forget clients that went quiet, so the table does not grow forever.
            if len(self._hits) > 10_000:
                for key in [key for key, value in self._hits.items() if not value or value[-1] <= now - WINDOW_SECONDS]:
                    del self._hits[key]
            return True
