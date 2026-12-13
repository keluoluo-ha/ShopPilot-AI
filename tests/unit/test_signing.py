"""Contract tests for TikTok Shop request signing and the signed client."""

import hashlib
import hmac
from pathlib import Path

import httpx
import pytest
import respx

from backend.integrations.tiktok_shop.signed_client import (
    EndpointConfig,
    SignedTikTokShopClient,
    load_endpoints,
)
from backend.integrations.tiktok_shop.signing import (
    build_signed_query,
    build_url,
    encode_body,
    sign_request,
)


def test_signature_is_hmac_sha256() -> None:
    sign = sign_request(
        app_secret="secret",
        path="/api/orders",
        params={"app_key": "key", "timestamp": "1700000000"},
        body='{"a":1}',
    )
    base = 'secret/api/ordersapp_keykeytimestamp1700000000{"a":1}secret'
    expected = hmac.new(b"secret", base.encode(), hashlib.sha256).hexdigest()
    assert sign == expected


def test_signature_ignores_sign_and_access_token() -> None:
    params = {"app_key": "k", "access_token": "t", "sign": "s", "page": "1"}
    a = sign_request(app_secret="sec", path="/p", params=params)
    b = sign_request(app_secret="sec", path="/p", params={"app_key": "k", "page": "1"})
    assert a == b


def test_signature_changes_with_path_and_body() -> None:
    base = sign_request(app_secret="sec", path="/a", params={"x": "1"})
    assert base != sign_request(app_secret="sec", path="/b", params={"x": "1"})
    assert base != sign_request(app_secret="sec", path="/a", params={"x": "1"}, body="{}")


def test_build_signed_query_contains_required_fields() -> None:
    query = build_signed_query(
        app_key="key", app_secret="sec", path="/p", access_token="tok", params={"page": "2"}
    )
    assert query["app_key"] == "key"
    assert query["access_token"] == "tok"
    assert query["page"] == "2"
    assert "timestamp" in query
    assert "sign" in query


def test_encode_body_is_canonical() -> None:
    assert encode_body({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert encode_body(None) is None


def test_build_url_sorts_query() -> None:
    url = build_url("https://api.example.com/", "/v1/orders", {"b": "2", "a": "1"})
    assert url == "https://api.example.com/v1/orders?a=1&b=2"


def test_load_endpoints_reads_yaml(tmp_path: Path) -> None:
    file = tmp_path / "endpoints.yaml"
    file.write_text('base_url: "https://api.example.com"\npaths:\n  orders: "/v1/orders"\n')
    config = load_endpoints(file)
    assert config.base_url == "https://api.example.com"
    assert config.path("orders") == "/v1/orders"


def test_unconfigured_endpoint_raises(tmp_path: Path) -> None:
    file = tmp_path / "endpoints.yaml"
    file.write_text('base_url: "https://api.example.com"\npaths:\n  orders: ""\n')
    config = load_endpoints(file)
    from backend.core.errors import NotConfiguredError

    with pytest.raises(NotConfiguredError):
        config.path("orders")


@pytest.fixture
def endpoints(tmp_path: Path) -> EndpointConfig:
    file = tmp_path / "endpoints.yaml"
    file.write_text('base_url: "https://api.example.com"\npaths:\n  orders: "/v1/orders"\n')
    return load_endpoints(file)


async def test_signed_client_calls_with_signature(
    endpoints: EndpointConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "tiktok_shop_app_key", "key")
    monkeypatch.setattr(settings, "tiktok_shop_app_secret", "sec")

    async def token_resolver(shop: str) -> str:
        return f"token-{shop}"

    client = SignedTikTokShopClient(token_resolver=token_resolver, endpoints=endpoints)
    with respx.mock(assert_all_called=True) as route:
        mocked = route.get(url__startswith="https://api.example.com/v1/orders").mock(
            return_value=httpx.Response(200, json={"code": 0, "data": {"orders": []}})
        )
        data = await client.get("orders", shop_external_id="shop-1", params={"page": "1"})

    assert data == {"orders": []}
    request = mocked.calls[0].request
    assert "sign=" in str(request.url)
    assert "access_token=token-shop-1" in str(request.url)
    assert request.url.params["app_key"] == "key"


async def test_signed_client_maps_api_errors(
    endpoints: EndpointConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.core.config import get_settings
    from backend.core.errors import ExternalServiceError

    settings = get_settings()
    monkeypatch.setattr(settings, "tiktok_shop_app_key", "key")
    monkeypatch.setattr(settings, "tiktok_shop_app_secret", "sec")

    async def token_resolver(shop: str) -> str:
        return "token"

    client = SignedTikTokShopClient(token_resolver=token_resolver, endpoints=endpoints)
    with respx.mock as route:
        route.get(url__startswith="https://api.example.com/v1/orders").mock(
            return_value=httpx.Response(200, json={"code": 105002, "message": "invalid token"})
        )
        with pytest.raises(ExternalServiceError):
            await client.get("orders", shop_external_id="shop-1")
