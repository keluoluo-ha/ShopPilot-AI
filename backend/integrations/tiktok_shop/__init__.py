"""TikTok Shop integration: adapter interface, mock and real implementations."""

from backend.integrations.tiktok_shop.factory import (
    get_tiktok_shop_adapter,
    reset_tiktok_shop_adapter,
)
from backend.integrations.tiktok_shop.mock import MockTikTokShopAdapter
from backend.integrations.tiktok_shop.provider import TikTokShopAdapter
from backend.integrations.tiktok_shop.real import RealTikTokShopAdapter

__all__ = [
    "TikTokShopAdapter",
    "MockTikTokShopAdapter",
    "RealTikTokShopAdapter",
    "get_tiktok_shop_adapter",
    "reset_tiktok_shop_adapter",
]
