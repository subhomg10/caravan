"""Simple rate limits for public and credential-sensitive endpoints.

Production deployments must configure Redis for shared limits across workers.
Local development uses a process-local fallback so SQLite/no-Docker setup stays
self-contained. Proxy headers are intentionally not trusted here.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from typing import Final

from fastapi import HTTPException, Request, status

from app.core.config import settings

logger = logging.getLogger(__name__)
DESTINATION_SEARCH_LIMIT: Final[int] = 90
DESTINATION_SEARCH_WINDOW: Final[int] = 60
AI_CHAT_LIMIT: Final[int] = 8
AI_CHAT_WINDOW: Final[int] = 60
AUTH_ATTEMPT_LIMIT: Final[int] = 10
AUTH_ATTEMPT_WINDOW: Final[int] = 15 * 60
_LOCAL_COUNTS: dict[str, tuple[int, int]] = {}
_LOCAL_LOCK = threading.Lock()


def _client_key(request: Request, namespace: str) -> str:
    # Do not trust arbitrary X-Forwarded-For values. Configure trusted proxy
    # handling at the ASGI host/load balancer if the deployed topology needs it.
    client_ip = request.client.host if request.client else "unknown"
    digest = hashlib.sha256(client_ip.encode("utf-8")).hexdigest()[:24]
    return f"caravan:{namespace}:{digest}"


def _consume_local(key: str, *, limit: int, window_seconds: int, now: float | None = None) -> bool:
    timestamp = time.time() if now is None else now
    window = int(timestamp // window_seconds)
    with _LOCAL_LOCK:
        previous = _LOCAL_COUNTS.get(key)
        if previous is None or previous[0] != window:
            _LOCAL_COUNTS[key] = (window, 1)
            allowed = True
        else:
            count = previous[1] + 1
            _LOCAL_COUNTS[key] = (window, count)
            allowed = count <= limit

        if len(_LOCAL_COUNTS) > 10_000:
            for entry_key, (entry_window, _) in list(_LOCAL_COUNTS.items()):
                if entry_window < window - 1:
                    _LOCAL_COUNTS.pop(entry_key, None)
        return allowed


async def _enforce_limit(
    request: Request,
    *,
    namespace: str,
    limit: int,
    window_seconds: int,
    error_code: str,
    error_message: str,
) -> None:
    key = _client_key(request, namespace)
    if not settings.redis_url:
        if settings.app_env.lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "shared_rate_limit_not_configured",
                    "message": "This service is temporarily unavailable until shared rate limiting is configured.",
                },
            )
        # Development can run without Docker/Redis. Keep generous local caps
        # so test suites and a single-user local session are not interrupted.
        dev_limit = max(limit, 500) if namespace == "auth" else limit
        allowed = _consume_local(key, limit=dev_limit, window_seconds=window_seconds)
    else:
        try:
            from redis.asyncio import Redis
            from redis.exceptions import RedisError
        except ImportError:
            logger.exception("Redis dependency is missing while REDIS_URL is configured")
            if settings.app_env.lower() == "production":
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail={"code": "shared_rate_limit_unavailable", "message": "This service is temporarily unavailable."},
                )
            allowed = _consume_local(key, limit=limit, window_seconds=window_seconds)
        else:
            client: Redis = Redis.from_url(
                settings.redis_url,
                socket_connect_timeout=1,
                socket_timeout=1,
                decode_responses=True,
            )
            try:
                window = int(time.time() // window_seconds)
                redis_key = f"{key}:{window}"
                count = await client.incr(redis_key)
                if count == 1:
                    await client.expire(redis_key, window_seconds + 2)
                allowed = count <= limit
            except RedisError:
                logger.exception("Shared rate limiter unavailable")
                if settings.app_env.lower() == "production":
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail={"code": "shared_rate_limit_unavailable", "message": "This service is temporarily unavailable."},
                    )
                allowed = _consume_local(key, limit=limit, window_seconds=window_seconds)
            finally:
                await client.aclose()

    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": error_code, "message": error_message},
            headers={"Retry-After": str(window_seconds)},
        )


async def limit_destination_search(request: Request) -> None:
    await _enforce_limit(
        request,
        namespace="provider-search",
        limit=DESTINATION_SEARCH_LIMIT,
        window_seconds=DESTINATION_SEARCH_WINDOW,
        error_code="destination_search_rate_limited",
        error_message="Too many provider searches in a short period. Please wait and try again.",
    )


async def limit_ai_requests(request: Request) -> None:
    await _enforce_limit(
        request,
        namespace="ai-generation",
        limit=AI_CHAT_LIMIT,
        window_seconds=AI_CHAT_WINDOW,
        error_code="ai_rate_limited",
        error_message="Caravan has received several AI requests in a short time. Please wait a moment and try again.",
    )


async def limit_auth_attempts(request: Request) -> None:
    await _enforce_limit(
        request,
        namespace="auth",
        limit=AUTH_ATTEMPT_LIMIT,
        window_seconds=AUTH_ATTEMPT_WINDOW,
        error_code="auth_rate_limited",
        error_message="Too many sign-in or registration attempts. Please wait before trying again.",
    )
