"""Pure ASGI sliding-window rate limiting middleware (SSE-streaming safe)."""

import time
from collections import defaultdict, deque
from threading import Lock
from typing import Deque, Dict, Tuple

from fastapi import status
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import get_settings


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by (bucket, client_ip)."""

    def __init__(self) -> None:
        self._hits: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def allow(
        self, bucket: str, client_key: str, max_requests: int, window_seconds: int = 60
    ) -> Tuple[bool, int]:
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


class RateLimitMiddleware:
    """Pure ASGI rate limiter so StreamingResponse (SSE) is never buffered."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        if not settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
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
            client = scope.get("client")
            client_ip = client[0] if client else "unknown"
            allowed, retry_after = rate_limiter.allow(
                bucket=bucket,
                client_key=client_ip,
                max_requests=limit,
                window_seconds=60,
            )
            if not allowed:
                response = JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Rate limit exceeded. Please retry shortly.",
                        "error_code": "rate_limit_exceeded",
                    },
                    headers={"Retry-After": str(retry_after)},
                )
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)
