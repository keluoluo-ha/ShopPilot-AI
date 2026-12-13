"""Tests for webhook helpers and OAuth endpoints (ASGI transport, no database).

Database-backed webhook tests live in tests/integration/test_webhooks.py.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from apps.api.v1.endpoints import auth, webhooks
from backend.core.errors import SellerOSError
from backend.integrations.tiktok_shop.factory import reset_tiktok_shop_adapter


def _app_with(router: object) -> FastAPI:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")  # type: ignore[arg-type]

    @app.exception_handler(SellerOSError)
    async def handler(request: object, exc: SellerOSError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={"code": exc.code, "message": exc.message, "data": exc.detail},
        )

    return app


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    app = _app_with(auth.router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    reset_tiktok_shop_adapter()


async def test_authorize_requires_tenant_header(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/auth/tiktok/authorize")
    assert response.status_code == 401


async def test_authorize_returns_url_with_state(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    store: dict[str, str] = {}

    async def fake_set(self: object, key: str, value: str, ex: int | None = None) -> None:
        store[key] = value

    fake = type("Fake", (), {"set": fake_set})()
    monkeypatch.setattr("backend.integrations.tiktok_shop.oauth_state.get_redis", lambda: fake)

    response = await client.get("/api/v1/auth/tiktok/authorize", headers={"X-Tenant-ID": "3"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["state"] in data["authorization_url"]
    assert list(store) == [f"oauth:state:tiktok:{data['state']}"]


async def test_callback_rejects_unknown_state(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    store: dict[str, str] = {}

    async def fake_get(self: object, key: str) -> str | None:
        return store.get(key)

    async def fake_delete(self: object, key: str) -> None:
        store.pop(key, None)

    fake = type("Fake", (), {"get": fake_get, "delete": fake_delete})()
    monkeypatch.setattr("backend.integrations.tiktok_shop.oauth_state.get_redis", lambda: fake)

    response = await client.get(
        "/api/v1/auth/tiktok/callback", params={"code": "c", "state": "unknown"}
    )
    assert response.status_code == 422


# ---------------------------------------------------------------- webhook helpers
def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_verify_signature_helpers() -> None:
    body = b'{"a":1}'
    assert webhooks.verify_signature(body, sign(body, "s"), "s")
    assert not webhooks.verify_signature(body, "wrong", "s")
    assert not webhooks.verify_signature(body, None, "s")


def test_extract_event_id_prefers_header() -> None:
    assert webhooks.extract_event_id({"event_id": "body"}, "header") == "header"
    assert webhooks.extract_event_id({"id": 5}, None) == "5"
    with pytest.raises(SellerOSError):
        webhooks.extract_event_id({}, None)


def test_extract_event_type_defaults_to_unknown() -> None:
    assert webhooks.extract_event_type({"event_type": "ORDER_CREATED"}) == "ORDER_CREATED"
    assert webhooks.extract_event_type({}) == "unknown"


@pytest.mark.integration
async def test_webhook_rejects_bad_signature_in_real_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.core.config import get_settings
    from backend.core.db import get_session as real_get_session

    settings = get_settings()
    monkeypatch.setattr(settings, "tiktok_shop_provider", "real")
    monkeypatch.setattr(settings, "tiktok_shop_app_secret", "secret")

    stored: list[dict[str, object]] = []

    class _FakeSession:
        def add(self, obj: object) -> None:
            stored.append({"obj": obj})

        async def commit(self) -> None:
            return None

        async def execute(self, stmt: object) -> object:
            class _Result:
                def scalar_one_or_none(self) -> None:
                    return None

            return _Result()

    async def _fake_session() -> AsyncIterator[_FakeSession]:
        yield _FakeSession()

    app = _app_with(webhooks.router)
    app.dependency_overrides[real_get_session] = _fake_session
    transport = httpx.ASGITransport(app=app)
    body = json.dumps({"event_id": "evt-2"}).encode()

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        bad = await client.post("/api/v1/webhooks/tiktok-shop", content=body)
        good = await client.post(
            "/api/v1/webhooks/tiktok-shop",
            content=body,
            headers={"X-TikTok-Signature": sign(body, "secret")},
        )

    assert bad.status_code == 401
    assert good.status_code == 200
    assert len(stored) == 1
