"""Adapter factory: selects the TikTok Shop implementation from settings."""

from backend.core.config import get_settings
from backend.integrations.tiktok_shop.mock import MockTikTokShopAdapter
from backend.integrations.tiktok_shop.oauth import (
    HttpTikTokOAuthClient,
    MockTikTokOAuthClient,
    TikTokOAuthClient,
)
from backend.integrations.tiktok_shop.provider import TikTokShopAdapter
from backend.integrations.tiktok_shop.real import RealTikTokShopAdapter

_adapter: TikTokShopAdapter | None = None
_oauth_client: TikTokOAuthClient | None = None


def _is_real() -> bool:
    return get_settings().tiktok_shop_provider.lower() == "real"


def get_tiktok_shop_adapter() -> TikTokShopAdapter:
    global _adapter
    if _adapter is None:
        _adapter = RealTikTokShopAdapter() if _is_real() else MockTikTokShopAdapter()
    return _adapter


def get_oauth_client() -> TikTokOAuthClient:
    global _oauth_client
    if _oauth_client is None:
        _oauth_client = HttpTikTokOAuthClient() if _is_real() else MockTikTokOAuthClient()
    return _oauth_client


def reset_tiktok_shop_adapter() -> None:
    """Clear the cached adapter and OAuth client (used by tests)."""
    global _adapter, _oauth_client
    _adapter = None
    _oauth_client = None
