"""Sliding-window rate limiting middleware for auth, search, and chat endpoints."""

import time
from collections import defaultdict, deque
from threading import Lock
from typing import Deque, Dict, Tuple

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by (bucket, client_ip)."""

    def __init__(self) -> None:
        self._hits: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def allow(self, bucket: str, client_key: str, max_requests: int, window_seconds: int = 60) -> Tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, client_key)

        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0


rate_limiter = SlidingWindowRateLimiter()


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Applies per-client rate limits to sensitive auth, search, and chat routes."""

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        if not settings.rate_limit_enabled:
            return await call_next(request)

        path = request.url.path
        prefix = settings.api_v1_prefix
        bucket: str | None = None
        limit = 0

        if path in (f"{prefix}/auth/login", f"{prefix}/auth/register", f"{prefix}/auth/refresh"):
            bucket = "auth"
            limit = settings.rate_limit_auth_per_minute
        elif path in (f"{prefix}/chat", f"{prefix}/search"):
            bucket = "rag"
            limit = settings.rate_limit_chat_per_minute

        if bucket is not None and limit > 0:
            client_ip = request.client.host if request.client else "unknown"
            allowed, retry_after = rate_limiter.allow(
                bucket=bucket,
                client_key=client_ip,
                max_requests=limit,
                window_seconds=60,
            )
            if not allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Rate limit exceeded. Please retry shortly.",
                        "error_code": "rate_limit_exceeded",
                    },
                    headers={"Retry-After": str(retry_after)},
                )

        return await call_next(request)
