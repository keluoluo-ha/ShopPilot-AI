"""HTTP client for the TikTok Shop Partner API with signing and retries.

Endpoint paths are configuration, not code: they live in
`config/tiktok_shop_endpoints.yaml` and must be filled from the official
documentation. An empty path raises `NotConfiguredError` - this client never
guesses an API address.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml  # type: ignore[import-untyped]
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from backend.core.config import get_settings
from backend.core.errors import (
    ExternalRateLimitError,
    ExternalServiceError,
    NotConfiguredError,
)
from backend.integrations.tiktok_shop.signing import (
    build_signed_query,
    build_url,
    encode_body,
)

TokenResolver = Callable[[str], Awaitable[str]]


@dataclass(frozen=True)
class EndpointConfig:
    base_url: str
    paths: dict[str, str]

    def path(self, name: str) -> str:
        configured = self.base_url and self.paths.get(name)
        if not configured:
            raise NotConfiguredError(
                f"TikTok Shop endpoint '{name}' is not configured. "
                "Fill config/tiktok_shop_endpoints.yaml from the official docs."
            )
        return self.paths[name]


def load_endpoints(path: Path | None = None) -> EndpointConfig:
    file = path or get_settings().tiktok_shop_endpoints_file
    if not file.exists():
        raise NotConfiguredError(f"Endpoint config file not found: {file}")
    data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
    paths = {key: (value or "").strip() for key, value in (data.get("paths") or {}).items()}
    return EndpointConfig(
        base_url=(data.get("base_url") or get_settings().tiktok_shop_api_base_url).strip(),
        paths=paths,
    )


class _RetryableStatus(Exception):
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class SignedTikTokShopClient:
    """Signed GET/POST caller with retry and error mapping."""

    def __init__(
        self,
        *,
        token_resolver: TokenResolver,
        endpoints: EndpointConfig | None = None,
        timeout: float = 30.0,
        max_attempts: int = 3,
    ) -> None:
        self._settings = get_settings()
        self._endpoints = endpoints or load_endpoints()
        self._token_resolver = token_resolver
        self._timeout = timeout
        self._max_attempts = max_attempts

    def _require_app(self) -> tuple[str, str]:
        app_key = self._settings.tiktok_shop_app_key
        app_secret = self._settings.tiktok_shop_app_secret
        if not app_key or not app_secret:
            raise NotConfiguredError("TIKTOK_SHOP_APP_KEY / TIKTOK_SHOP_APP_SECRET are not set")
        return app_key, app_secret

    async def request(
        self,
        endpoint: str,
        *,
        shop_external_id: str,
        method: str = "GET",
        params: dict[str, str] | None = None,
        body: object | None = None,
    ) -> dict[str, Any]:
        app_key, app_secret = self._require_app()
        path = self._endpoints.path(endpoint)
        access_token = await self._token_resolver(shop_external_id)
        payload = encode_body(body)
        query = build_signed_query(
            app_key=app_key,
            app_secret=app_secret,
            path=path,
            access_token=access_token,
            params=params,
            body=payload,
        )
        url = build_url(self._endpoints.base_url, path, query)

        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential(multiplier=0.5, max=8),
            retry=retry_if_exception_type(_RetryableStatus),
            reraise=True,
        ):
            with attempt:
                try:
                    async with httpx.AsyncClient(timeout=self._timeout) as client:
                        response = await client.request(
                            method,
                            url,
                            content=payload,
                            headers={"Content-Type": "application/json"},
                        )
                except httpx.HTTPError as exc:
                    raise ExternalServiceError(f"TikTok Shop request failed: {exc}") from exc
                if response.status_code == 429:
                    raise _RetryableStatus(429)
                if response.status_code >= 500:
                    raise _RetryableStatus(response.status_code)
                if response.status_code >= 400:
                    raise ExternalServiceError(
                        f"TikTok Shop returned {response.status_code}",
                        detail={"body": response.text[:500]},
                    )
                data: dict[str, Any] = response.json()
                if data.get("code") not in (None, 0):
                    raise ExternalServiceError(
                        "TikTok Shop API error",
                        detail={"code": data.get("code"), "message": data.get("message")},
                    )
                result: dict[str, Any] = data.get("data", data)
                return result

        # Unreachable: AsyncRetrying either returns or raises.
        raise ExternalRateLimitError("TikTok Shop rate limit retries exhausted")

    async def get(
        self, endpoint: str, *, shop_external_id: str, params: dict[str, str] | None = None
    ) -> dict[str, Any]:
        return await self.request(
            endpoint, shop_external_id=shop_external_id, method="GET", params=params
        )

    async def post(
        self,
        endpoint: str,
        *,
        shop_external_id: str,
        body: object | None = None,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return await self.request(
            endpoint,
            shop_external_id=shop_external_id,
            method="POST",
            params=params,
            body=body,
        )
