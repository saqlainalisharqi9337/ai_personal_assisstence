"""In-memory sliding-window rate limiter for API and AI endpoints."""

from collections import defaultdict, deque
import threading
import time
from fastapi import HTTPException, Request, status

from app.config import get_settings


class SlidingWindowRateLimiter:
    """Thread-safe sliding window rate limiter keyed by client IP and bucket."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please wait a moment and try again.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)


rate_limiter = SlidingWindowRateLimiter()


def _client_key(request: Request, prefix: str) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")
    return f"{prefix}:{ip}"


def limit_general(request: Request) -> None:
    """Apply general API rate limit."""
    settings = get_settings()
    rate_limiter.check(
        _client_key(request, "general"),
        settings.rate_limit_requests,
        settings.rate_limit_window_seconds,
    )


def limit_ai(request: Request) -> None:
    """Apply stricter rate limit to AI chat/planning endpoints."""
    settings = get_settings()
    rate_limiter.check(
        _client_key(request, "ai"),
        settings.ai_rate_limit_requests,
        settings.ai_rate_limit_window_seconds,
    )


def limit_auth(request: Request) -> None:
    """Protect auth endpoints against brute-force attempts."""
    rate_limiter.check(_client_key(request, "auth"), 20, 60)
