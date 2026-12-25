"""
In-memory limit on failed logins, so 6-character access codes can't be
guessed by trying many quickly.

Failures are counted per (client IP, speaker name) over a sliding window.
Keying on the name as well as the IP matters behind a reverse proxy: if the
proxy's client-IP forwarding isn't configured, every request appears to come
from the proxy, and an IP-only limit would lock out everyone at once. With the
name in the key, failures for one name never block anyone logging in as
another name.

State lives in this process's memory: it resets on restart and isn't shared
between processes. That's fine for the single uvicorn process this app runs.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60
_MAX_TRACKED_KEYS = 10_000  # bound memory if someone sprays random names


class LoginRateLimiter:
    def __init__(
        self,
        max_failures: int = MAX_FAILURES,
        window_seconds: float = WINDOW_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._clock = clock
        self._failures: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(ip: str, speaker: str) -> tuple[str, str]:
        return ip, speaker.strip().casefold()

    def _recent(self, key: tuple[str, str], now: float) -> deque[float] | None:
        times = self._failures.get(key)
        if times is None:
            return None
        while times and now - times[0] >= self.window_seconds:
            times.popleft()
        if not times:
            del self._failures[key]
            return None
        return times

    def retry_after(self, ip: str, speaker: str) -> int:
        """Seconds until another attempt is allowed; 0 if allowed now."""
        with self._lock:
            now = self._clock()
            times = self._recent(self._key(ip, speaker), now)
            if times is None or len(times) < self.max_failures:
                return 0
            return max(1, int(times[0] + self.window_seconds - now + 0.999))

    def record_failure(self, ip: str, speaker: str) -> None:
        with self._lock:
            now = self._clock()
            if len(self._failures) >= _MAX_TRACKED_KEYS:
                self._prune(now)
            key = self._key(ip, speaker)
            times = self._recent(key, now)
            if times is None:
                times = self._failures[key] = deque()
            times.append(now)

    def reset(self, ip: str, speaker: str) -> None:
        """Forget failures after a successful login."""
        with self._lock:
            self._failures.pop(self._key(ip, speaker), None)

    def _prune(self, now: float) -> None:
        for key in list(self._failures):
            self._recent(key, now)
        if len(self._failures) >= _MAX_TRACKED_KEYS:  # still full: drop the oldest
            oldest = sorted(self._failures, key=lambda k: self._failures[k][-1])
            for key in oldest[: len(oldest) // 2]:
                del self._failures[key]


login_limiter = LoginRateLimiter()
