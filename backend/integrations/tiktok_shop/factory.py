"""Adapter factory: selects the TikTok Shop implementation from settings."""

from backend.core.config import get_settings
from backend.integrations.tiktok_shop.mock import MockTikTokShopAdapter
from backend.integrations.tiktok_shop.provider import TikTokShopAdapter
from backend.integrations.tiktok_shop.real import RealTikTokShopAdapter

_adapter: TikTokShopAdapter | None = None


def get_tiktok_shop_adapter() -> TikTokShopAdapter:
    global _adapter
    if _adapter is None:
        provider = get_settings().tiktok_shop_provider.lower()
        _adapter = RealTikTokShopAdapter() if provider == "real" else MockTikTokShopAdapter()
    return _adapter


def reset_tiktok_shop_adapter() -> None:
    """Clear the cached adapter (used by tests)."""
    global _adapter
    _adapter = None
