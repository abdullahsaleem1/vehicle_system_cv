"""In-process request metrics and per-IP rate limiting (NFR-09, NFR-21)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class Metrics:
    def __init__(self, window_s: float = 60.0) -> None:
        self.window = window_s
        self.samples: deque[tuple[float, float]] = deque()
        self.lock = threading.Lock()

    def observe(self, ms: float) -> None:
        now = time.time()
        with self.lock:
            self.samples.append((now, ms))
            while self.samples and self.samples[0][0] < now - self.window:
                self.samples.popleft()

    def snapshot(self) -> tuple[float | None, float | None, int]:
        now = time.time()
        with self.lock:
            vals = sorted(ms for t, ms in self.samples if t >= now - self.window)
        if not vals:
            return None, None, 0
        p = lambda q: round(vals[min(int(q * len(vals)), len(vals) - 1)], 2)  # noqa: E731
        return p(0.50), p(0.95), len(vals)


class RateLimiter:
    """Sliding-window limiter: at most ``limit`` requests per ``window_s`` per key."""

    def __init__(self, limit: int, window_s: float = 60.0) -> None:
        self.limit = limit
        self.window = window_s
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        now = time.time()
        with self.lock:
            q = self.hits[key]
            while q and q[0] < now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = int(self.window - (now - q[0])) + 1
                return False, retry
            q.append(now)
            return True, 0


metrics = Metrics()
