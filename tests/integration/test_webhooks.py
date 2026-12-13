"""Database-backed webhook tests (marker: integration, Docker PostgreSQL)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.v1.endpoints import webhooks
from backend.core.db import get_session
from backend.core.errors import SellerOSError

pytestmark = pytest.mark.integration


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(webhooks.router, prefix="/api/v1")

    @app.exception_handler(SellerOSError)
    async def handler(request: object, exc: SellerOSError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={"code": exc.code, "message": exc.message, "data": exc.detail},
        )

    async def _session() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_session] = _session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_webhook_stores_event_idempotently(
    client: httpx.AsyncClient, test_tenant_id: int
) -> None:
    payload = {
        "event_id": f"evt-{test_tenant_id}",
        "event_type": "ORDER_CREATED",
        "data": {"id": 1},
    }
    body = json.dumps(payload).encode()

    first = await client.post("/api/v1/webhooks/tiktok-shop", content=body)
    second = await client.post("/api/v1/webhooks/tiktok-shop", content=body)

    assert first.status_code == 200
    assert first.json()["data"]["status"] == "received"
    assert second.json()["data"]["status"] == "duplicate"


async def test_webhook_rejects_invalid_json(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/webhooks/tiktok-shop",
        content=b"not-json",
        headers={"X-Event-ID": "evt-bad"},
    )
    assert response.status_code == 422
