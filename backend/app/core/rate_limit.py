"""
Thread-safe sliding-window rate limiter with optional Redis backend.

Uses Redis sorted sets when REDIS_URL is configured and the `redis` package is
installed, enabling consistent limits across multi-worker deployments. Falls
back gracefully to the in-memory limiter when REDIS_URL is unset or unreachable.
"""
import logging
import threading
import time
import uuid
from collections import deque

logger = logging.getLogger(__name__)


class SlidingWindowRateLimiter:
    def __init__(self, max_attempts: int = 10, window_seconds: int = 60):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        """Record an attempt for `key`. Returns (allowed, retry_after_seconds)."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._hits.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.max_attempts:
                retry_after = max(1, int(self.window_seconds - (now - dq[0])) + 1)
                return False, retry_after
            dq.append(now)
            return True, 0

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


class RedisSlidingWindowRateLimiter:
    """Multi-worker sliding-window limiter backed by Redis sorted sets."""

    def __init__(
        self,
        redis_url: str,
        max_attempts: int = 10,
        window_seconds: int = 60,
        prefix: str = "ratelimit:",
    ):
        import redis  # Lazy import so Redis is optional

        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.prefix = prefix
        self._redis = redis.Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
        self._fallback = SlidingWindowRateLimiter(max_attempts, window_seconds)

    def allow(self, key: str) -> tuple[bool, int]:
        redis_key = f"{self.prefix}{key}"
        now = time.time()
        cutoff = now - self.window_seconds
        try:
            pipe = self._redis.pipeline()
            pipe.zremrangebyscore(redis_key, 0, cutoff)
            pipe.zcard(redis_key)
            _, current_count = pipe.execute()
            if current_count >= self.max_attempts:
                return False, self.window_seconds
            pipe = self._redis.pipeline()
            pipe.zadd(redis_key, {f"{now}:{uuid.uuid4().hex[:6]}": now})
            pipe.expire(redis_key, self.window_seconds + 5)
            pipe.execute()
            return True, 0
        except Exception as exc:
            logger.warning("Redis rate limiter unavailable (%s); falling back to memory.", exc)
            return self._fallback.allow(key)

    def reset(self, key: str | None = None) -> None:
        try:
            if key is None:
                for k in self._redis.scan_iter(f"{self.prefix}*"):
                    self._redis.delete(k)
            else:
                self._redis.delete(f"{self.prefix}{key}")
        except Exception:
            pass
        self._fallback.reset(key)


def create_rate_limiter(
    max_attempts: int = 10,
    window_seconds: int = 60,
    redis_url: str = "",
):
    """Return Redis-backed limiter when redis_url is set and package exists, else in-memory."""
    if redis_url:
        try:
            return RedisSlidingWindowRateLimiter(redis_url, max_attempts, window_seconds)
        except ImportError:
            logger.warning("REDIS_URL set but `redis` package not installed; using in-memory rate limiter.")
    return SlidingWindowRateLimiter(max_attempts, window_seconds)
