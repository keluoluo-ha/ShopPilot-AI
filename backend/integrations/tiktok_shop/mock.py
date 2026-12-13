"""Mock TikTok Shop adapter backed by deterministic demo data.

Every record is marked `data_source="demo"`. No network access.
"""

from __future__ import annotations

import base64
from datetime import datetime
from typing import Any

from backend.core.errors import NotFoundError
from backend.integrations.tiktok_shop.fixtures import demo_data
from backend.integrations.tiktok_shop.provider import TikTokShopAdapter
from backend.integrations.tiktok_shop.schemas import (
    InventoryItem,
    OrderInfo,
    Page,
    ProductInfo,
    ReturnItem,
    ShopInfo,
)


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode()


def _decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return int(base64.urlsafe_b64decode(cursor.encode()).decode())
    except (ValueError, UnicodeDecodeError):
        return 0


def _paginate(items: list[Any], cursor: str | None, limit: int) -> Page[Any]:
    offset = _decode_cursor(cursor)
    window = items[offset : offset + limit]
    next_offset = offset + limit
    next_cursor = _encode_cursor(next_offset) if next_offset < len(items) else None
    return Page(items=window, next_cursor=next_cursor, total=len(items))


class MockTikTokShopAdapter(TikTokShopAdapter):
    def __init__(self) -> None:
        self._shops = {shop.external_id: shop for shop in demo_data.SHOPS}
        self._products = {
            shop.external_id: demo_data.generate_products(shop) for shop in demo_data.SHOPS
        }
        self._orders = {
            shop.external_id: demo_data.generate_orders(shop, self._products[shop.external_id])
            for shop in demo_data.SHOPS
        }
        self._inventory = {
            shop.external_id: demo_data.generate_inventory(self._products[shop.external_id])
            for shop in demo_data.SHOPS
        }
        self._returns = {
            shop.external_id: demo_data.generate_returns(shop, self._orders[shop.external_id])
            for shop in demo_data.SHOPS
        }

    def _shop(self, shop_external_id: str) -> ShopInfo:
        shop = self._shops.get(shop_external_id)
        if shop is None:
            raise NotFoundError(f"Unknown demo shop: {shop_external_id}")
        return shop

    async def get_shop_info(self, shop_external_id: str) -> ShopInfo:
        return self._shop(shop_external_id)

    async def list_products(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
        updated_after: datetime | None = None,
    ) -> Page[ProductInfo]:
        self._shop(shop_external_id)
        return _paginate(self._products[shop_external_id], cursor, limit)

    async def get_product(self, shop_external_id: str, product_external_id: str) -> ProductInfo:
        self._shop(shop_external_id)
        for product in self._products[shop_external_id]:
            if product.external_id == product_external_id:
                return product
        raise NotFoundError(f"Unknown demo product: {product_external_id}")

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
        self._shop(shop_external_id)
        orders = self._orders[shop_external_id]
        if start is not None:
            orders = [o for o in orders if o.ordered_at_utc >= start]
        if end is not None:
            orders = [o for o in orders if o.ordered_at_utc <= end]
        if status is not None:
            orders = [o for o in orders if o.status == status]
        return _paginate(orders, cursor, limit)

    async def list_inventory(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> Page[InventoryItem]:
        self._shop(shop_external_id)
        return _paginate(self._inventory[shop_external_id], cursor, limit)

    async def list_returns(
        self,
        shop_external_id: str,
        *,
        cursor: str | None = None,
        limit: int = 20,
    ) -> Page[ReturnItem]:
        self._shop(shop_external_id)
        return _paginate(self._returns[shop_external_id], cursor, limit)

    async def get_order(self, shop_external_id: str, order_external_id: str) -> OrderInfo:
        self._shop(shop_external_id)
        for order in self._orders[shop_external_id]:
            if order.external_id == order_external_id:
                return order
        raise NotFoundError(f"Unknown demo order: {order_external_id}")
