"""Health check endpoint: app, PostgreSQL and Redis."""

import redis.asyncio as aioredis
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.db import get_session
from backend.core.redis import get_redis
from backend.core.response import ApiResponse

router = APIRouter(tags=["health"])


async def _check_postgres(session: AsyncSession) -> str:
    try:
        await session.execute(text("SELECT 1"))
        return "ok"
    except Exception:  # noqa: BLE001 - health check reports, never raises
        return "unavailable"


async def _check_redis() -> str:
    try:
        await get_redis().ping()
        return "ok"
    except (aioredis.RedisError, OSError):
        return "unavailable"


@router.get("/health")
async def health(session: AsyncSession = Depends(get_session)) -> ApiResponse[dict[str, str]]:
    return ApiResponse.ok(
        {
            "app": "ok",
            "postgres": await _check_postgres(session),
            "redis": await _check_redis(),
        }
    )
