"""TikTok Shop OAuth 2.0 client.

Two implementations behind one interface:
- `MockTikTokOAuthClient`: deterministic demo tokens, no network.
- `HttpTikTokOAuthClient`: real HTTP calls; endpoints must be configured
  (they are never hardcoded from memory).

Token exchange responses are parsed into `OAuthTokenSet`, then encrypted by
the caller before being persisted in `shop_authorizations`.
"""

from __future__ import annotations

import hashlib
import secrets
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx

from backend.core.config import get_settings
from backend.core.errors import ExternalServiceError, NotConfiguredError


@dataclass(frozen=True)
class OAuthTokenSet:
    access_token: str
    refresh_token: str
    token_type: str
    scope: str | None
    access_expires_at: datetime
    refresh_expires_at: datetime | None
    shop_external_id: str
    shop_name: str | None = None


class TikTokOAuthClient(ABC):
    """Builds the authorization URL and exchanges codes/refresh tokens."""

    @abstractmethod
    def authorization_url(self, *, state: str) -> str: ...

    @abstractmethod
    async def exchange_code(self, code: str) -> OAuthTokenSet: ...

    @abstractmethod
    async def refresh(self, refresh_token: str) -> OAuthTokenSet: ...


class MockTikTokOAuthClient(TikTokOAuthClient):
    """Deterministic offline OAuth flow for development and tests."""

    def __init__(self, *, lifetime: timedelta = timedelta(hours=12)) -> None:
        self._lifetime = lifetime

    def authorization_url(self, *, state: str) -> str:
        query = urlencode(
            {
                "app_key": "mock-app-key",
                "state": state,
                "redirect_uri": get_settings().tiktok_shop_redirect_uri,
                "mock": "1",
            }
        )
        return f"http://localhost:8000/mock-oauth/authorize?{query}"

    def _tokens(self, seed: str) -> OAuthTokenSet:
        digest = hashlib.sha256(seed.encode()).hexdigest()[:16]
        now = datetime.now(UTC)
        return OAuthTokenSet(
            access_token=f"mock-access-{digest}",
            refresh_token=f"mock-refresh-{digest}",
            token_type="bearer",
            scope="seller.product.read,seller.order.read",
            access_expires_at=now + self._lifetime,
            refresh_expires_at=now + timedelta(days=30),
            shop_external_id="demo-shop-th-001",
            shop_name="Demo Shop Thailand",
        )

    async def exchange_code(self, code: str) -> OAuthTokenSet:
        return self._tokens(f"code:{code}")

    async def refresh(self, refresh_token: str) -> OAuthTokenSet:
        return self._tokens(f"refresh:{refresh_token}:{secrets.token_hex(4)}")


class HttpTikTokOAuthClient(TikTokOAuthClient):
    """Real OAuth client. Endpoints come from settings, never from memory."""

    def __init__(self, *, timeout: float = 30.0) -> None:
        self._settings = get_settings()
        self._timeout = timeout

    def _require(self, value: str, name: str) -> str:
        if not value:
            raise NotConfiguredError(f"{name} is not configured")
        return value

    def authorization_url(self, *, state: str) -> str:
        authorize_url = self._require(
            self._settings.tiktok_shop_authorize_url, "TIKTOK_SHOP_AUTHORIZE_URL"
        )
        query = urlencode(
            {
                "app_key": self._require(self._settings.tiktok_shop_app_key, "TIKTOK_SHOP_APP_KEY"),
                "redirect_uri": self._settings.tiktok_shop_redirect_uri,
                "state": state,
            }
        )
        return f"{authorize_url}?{query}"

    async def _token_request(self, payload: dict[str, str]) -> OAuthTokenSet:
        token_url = self._require(self._settings.tiktok_shop_token_url, "TIKTOK_SHOP_TOKEN_URL")
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                response = await client.post(token_url, json=payload)
            except httpx.HTTPError as exc:
                raise ExternalServiceError(f"TikTok token endpoint failed: {exc}") from exc
        if response.status_code >= 400:
            raise ExternalServiceError(
                f"TikTok token endpoint returned {response.status_code}",
                detail={"body": response.text[:500]},
            )
        data = response.json().get("data", response.json())
        now = datetime.now(UTC)
        return OAuthTokenSet(
            access_token=data["access_token"],
            refresh_token=data.get("refresh_token", ""),
            token_type=data.get("token_type", "bearer"),
            scope=data.get("scope"),
            access_expires_at=now + timedelta(seconds=int(data.get("access_token_expire_in", 0))),
            refresh_expires_at=(
                now + timedelta(seconds=int(data["refresh_token_expire_in"]))
                if data.get("refresh_token_expire_in")
                else None
            ),
            shop_external_id=str(data.get("shop_id", "")),
            shop_name=data.get("shop_name"),
        )

    async def exchange_code(self, code: str) -> OAuthTokenSet:
        return await self._token_request(
            {
                "app_key": self._require(self._settings.tiktok_shop_app_key, "TIKTOK_SHOP_APP_KEY"),
                "app_secret": self._require(
                    self._settings.tiktok_shop_app_secret, "TIKTOK_SHOP_APP_SECRET"
                ),
                "auth_code": code,
                "grant_type": "authorized_code",
            }
        )

    async def refresh(self, refresh_token: str) -> OAuthTokenSet:
        return await self._token_request(
            {
                "app_key": self._require(self._settings.tiktok_shop_app_key, "TIKTOK_SHOP_APP_KEY"),
                "app_secret": self._require(
                    self._settings.tiktok_shop_app_secret, "TIKTOK_SHOP_APP_SECRET"
                ),
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        )
