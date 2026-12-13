"""Real TikTok Shop Partner API adapter (Phase 1B/2).

Not implemented yet: official API access (developer app, OAuth scopes and
market availability) must be verified first. No endpoints or payloads are
invented here.
"""

from datetime import datetime

from backend.core.errors import NotConfiguredError
from backend.integrations.tiktok_shop.provider import TikTokShopAdapter
from backend.integrations.tiktok_shop.schemas import (
    InventoryItem,
    OrderInfo,
    Page,
    ProductInfo,
    ReturnItem,
    ShopInfo,
)

_MESSAGE = (
    "TikTok Shop Partner API integration lands in Phase 1B. "
    "See docs/API_INTEGRATION.md; use TIKTOK_SHOP_PROVIDER=mock for development."
)


class RealTikTokShopAdapter(TikTokShopAdapter):
    async def get_shop_info(self, shop_external_id: str) -> ShopInfo:
        raise NotConfiguredError(_MESSAGE)

    async def list_products(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
        updated_after: datetime | None = None,
    ) -> Page[ProductInfo]:
        raise NotConfiguredError(_MESSAGE)

    async def get_product(self, shop_external_id: str, product_external_id: str) -> ProductInfo:
        raise NotConfiguredError(_MESSAGE)

    async def list_orders(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
        start: datetime | None = None,
        end: datetime | None = None,
        status: str | None = None,
    ) -> Page[OrderInfo]:
        raise NotConfiguredError(_MESSAGE)

    async def list_inventory(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> Page[InventoryItem]:
        raise NotConfiguredError(_MESSAGE)

    async def list_returns(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> Page[ReturnItem]:
        raise NotConfiguredError(_MESSAGE)

    async def get_order(self, shop_external_id: str, order_external_id: str) -> OrderInfo:
        raise NotConfiguredError(_MESSAGE)
