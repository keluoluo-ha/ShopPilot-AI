"""Tests for secret encryption and OAuth state handling (no network)."""

import pytest

from backend.core import crypto
from backend.core.config import get_settings
from backend.core.errors import NotConfiguredError, ValidationError
from backend.integrations.tiktok_shop.oauth import MockTikTokOAuthClient
from backend.integrations.tiktok_shop.oauth_state import OAuthState, issue_state


@pytest.fixture(autouse=True)
def _key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "token_encryption_key", crypto.generate_key())


def test_encrypt_roundtrip() -> None:
    secret = "access-token-abc123"
    ciphertext = crypto.encrypt_secret(secret)
    assert ciphertext != secret
    assert ciphertext.startswith("v1:")
    assert crypto.decrypt_secret(ciphertext) == secret


def test_encrypt_is_randomized() -> None:
    assert crypto.encrypt_secret("same") != crypto.encrypt_secret("same")


def test_decrypt_with_wrong_key_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    ciphertext = crypto.encrypt_secret("secret")
    monkeypatch.setattr(get_settings(), "token_encryption_key", crypto.generate_key())
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_secret(ciphertext)


def test_missing_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "token_encryption_key", "")
    with pytest.raises(NotConfiguredError):
        crypto.encrypt_secret("secret")


class _FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.store[key] = value

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def delete(self, key: str) -> None:
        self.store.pop(key, None)


@pytest.fixture
def fake_redis(monkeypatch: pytest.MonkeyPatch) -> _FakeRedis:
    fake = _FakeRedis()
    monkeypatch.setattr("backend.integrations.tiktok_shop.oauth_state.get_redis", lambda: fake)
    return fake


async def test_state_is_single_use(fake_redis: _FakeRedis) -> None:
    from backend.integrations.tiktok_shop.oauth_state import consume_state

    issued = await issue_state(tenant_id=7, shop_external_id="demo-shop-th-001")
    assert isinstance(issued, OAuthState)
    consumed = await consume_state(issued.state)
    assert consumed.tenant_id == 7
    with pytest.raises(ValidationError):
        await consume_state(issued.state)


async def test_unknown_state_rejected(fake_redis: _FakeRedis) -> None:
    from backend.integrations.tiktok_shop.oauth_state import consume_state

    with pytest.raises(ValidationError):
        await consume_state("not-a-real-state")


async def test_mock_oauth_is_deterministic() -> None:
    client = MockTikTokOAuthClient()
    first = await client.exchange_code("code-1")
    second = await client.exchange_code("code-1")
    assert first.access_token == second.access_token
    assert first.access_token.startswith("mock-access-")
    assert first.access_expires_at > first.access_expires_at.replace(year=2000)


def test_mock_authorization_url_contains_state() -> None:
    url = MockTikTokOAuthClient().authorization_url(state="abc")
    assert "state=abc" in url
