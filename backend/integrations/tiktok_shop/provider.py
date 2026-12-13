"""TikTok Shop adapter interface.

Implementations:
- MockTikTokShopAdapter: deterministic demo data (Phase 1A)
- RealTikTokShopAdapter: Partner API via OAuth (Phase 1B/2)
"""

from abc import ABC, abstractmethod
from datetime import datetime

from backend.integrations.tiktok_shop.schemas import (
    InventoryItem,
    OrderInfo,
    Page,
    ProductInfo,
    ReturnItem,
    ShopInfo,
)


class TikTokShopAdapter(ABC):
    """Uniform boundary for all TikTok Shop data access."""

    @abstractmethod
    async def get_shop_info(self, shop_external_id: str) -> ShopInfo: ...

    @abstractmethod
    async def list_products(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
        updated_after: datetime | None = None,
    ) -> Page[ProductInfo]: ...

    @abstractmethod
    async def get_product(self, shop_external_id: str, product_external_id: str) -> ProductInfo: ...

    @abstractmethod
    async def list_orders(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
        start: datetime | None = None,
        end: datetime | None = None,
        status: str | None = None,
    ) -> Page[OrderInfo]: ...

    @abstractmethod
    async def list_inventory(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> Page[InventoryItem]: ...

    @abstractmethod
    async def list_returns(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> Page[ReturnItem]: ...

    @abstractmethod
    async def get_order(self, shop_external_id: str, order_external_id: str) -> OrderInfo: ...
