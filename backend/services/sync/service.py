"""Idempotent sync from a TikTok Shop adapter into PostgreSQL.

Design rules:
- Every write is an upsert keyed by `(tenant_id, shop_id, source, external_id)`
  (or the model's equivalent scope key), so running a sync twice never
  duplicates rows.
- A `SyncJob` row records cursor, item counts and errors per resource type.
- The adapter is injected, so the Mock and the Real adapter share this code.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.errors import SellerOSError
from backend.integrations.tiktok_shop.provider import TikTokShopAdapter
from backend.integrations.tiktok_shop.schemas import (
    InventoryItem,
    OrderInfo,
    ProductInfo,
    ReturnItem,
)
from database.models.ecommerce import Inventory, Order, OrderItem, Product, ProductSku, Return
from database.models.identity import Shop
from database.models.integration import SyncJob

logger = structlog.get_logger(__name__)

RESOURCE_TYPES = ("shop", "products", "orders", "inventory", "returns")
PAGE_LIMIT = 100
MAX_PAGES = 500


@dataclass
class SyncResult:
    resource_type: str
    items_synced: int = 0
    pages: int = 0
    cursor: str | None = None
    status: str = "succeeded"
    error: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


class SyncService:
    def __init__(
        self,
        session: AsyncSession,
        adapter: TikTokShopAdapter,
        *,
        tenant_id: int,
        shop: Shop,
    ) -> None:
        self._session = session
        self._adapter = adapter
        self._tenant_id = tenant_id
        self._shop = shop
        self._external_id = shop.platform_shop_id

    # ---------------------------------------------------------------- jobs
    async def _start_job(self, resource_type: str, cursor: str | None) -> SyncJob:
        job = SyncJob(
            tenant_id=self._tenant_id,
            shop_id=self._shop.id,
            resource_type=resource_type,
            cursor=cursor,
            status="running",
            started_at=datetime.now(UTC),
        )
        self._session.add(job)
        await self._session.flush()
        return job

    async def _finish_job(self, job: SyncJob, result: SyncResult) -> None:
        job.status = result.status
        job.items_synced = result.items_synced
        job.cursor = result.cursor
        job.finished_at = datetime.now(UTC)
        job.error = {"message": result.error} if result.error else None
        await self._session.flush()

    async def _last_cursor(self, resource_type: str) -> str | None:
        row = (
            await self._session.execute(
                select(SyncJob.cursor)
                .where(
                    SyncJob.tenant_id == self._tenant_id,
                    SyncJob.shop_id == self._shop.id,
                    SyncJob.resource_type == resource_type,
                    SyncJob.status == "succeeded",
                )
                .order_by(SyncJob.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        return row

    async def _run(
        self, resource_type: str, handler: Callable[[Any], Awaitable[None]], *, full: bool
    ) -> SyncResult:
        cursor = None if full else await self._last_cursor(resource_type)
        result = SyncResult(resource_type=resource_type, cursor=cursor)
        job = await self._start_job(resource_type, cursor)
        try:
            pages = 0
            while pages < MAX_PAGES:
                page = await self._fetch(resource_type, cursor)
                for item in page.items:
                    await handler(item)
                    result.items_synced += 1
                pages += 1
                result.pages = pages
                cursor = page.next_cursor
                if cursor is None:
                    break
                await self._session.commit()
            result.cursor = cursor
            await self._session.commit()
        except SellerOSError as exc:
            result.status = "failed"
            result.error = exc.message
            await self._finish_job(job, result)
            await self._session.commit()
            logger.warning(
                "sync_failed",
                resource=resource_type,
                shop=self._external_id,
                error=exc.message,
            )
        await self._finish_job(job, result)
        await self._session.commit()
        return result

    async def _fetch(self, resource_type: str, cursor: str | None) -> Any:
        match resource_type:
            case "products":
                return await self._adapter.list_products(
                    self._external_id, cursor=cursor, limit=PAGE_LIMIT
                )
            case "orders":
                return await self._adapter.list_orders(
                    self._external_id, cursor=cursor, limit=PAGE_LIMIT
                )
            case "inventory":
                return await self._adapter.list_inventory(
                    self._external_id, cursor=cursor, limit=PAGE_LIMIT
                )
            case "returns":
                return await self._adapter.list_returns(
                    self._external_id, cursor=cursor, limit=PAGE_LIMIT
                )
        raise ValueError(f"Unsupported resource type: {resource_type}")

    # ------------------------------------------------------------- handlers
    async def sync_shop(self) -> SyncResult:
        info = await self._adapter.get_shop_info(self._external_id)
        self._shop.name = info.name
        self._shop.data_source = info.data_source
        self._shop.authorization_status = "authorized"
        await self._session.commit()
        return SyncResult(resource_type="shop", items_synced=1, status="succeeded")

    async def sync_products(self, *, full: bool = False) -> SyncResult:
        return await self._run("products", self._upsert_product, full=full)

    async def sync_orders(self, *, full: bool = False) -> SyncResult:
        return await self._run("orders", self._upsert_order, full=full)

    async def sync_inventory(self, *, full: bool = False) -> SyncResult:
        return await self._run("inventory", self._upsert_inventory, full=full)

    async def sync_returns(self, *, full: bool = False) -> SyncResult:
        return await self._run("returns", self._upsert_return, full=full)

    async def sync_all(self, *, full: bool = False) -> list[SyncResult]:
        results = [await self.sync_shop()]
        results.append(await self.sync_products(full=full))
        results.append(await self.sync_orders(full=full))
        results.append(await self.sync_inventory(full=full))
        results.append(await self.sync_returns(full=full))
        return results

    # ---------------------------------------------------------------- upserts
    async def _upsert_product(self, info: ProductInfo) -> None:
        product = (
            await self._session.execute(
                select(Product).where(
                    Product.tenant_id == self._tenant_id,
                    Product.shop_id == self._shop.id,
                    Product.source == "tiktok_shop",
                    Product.external_id == info.external_id,
                )
            )
        ).scalar_one_or_none()
        values = {
            "title": info.title,
            "category_id": info.category_id,
            "status": info.status,
            "currency": info.currency,
            "price_amount": info.price,
            "image_url": info.image_url,
            "synced_at": datetime.now(UTC),
        }
        if product is None:
            product = Product(
                tenant_id=self._tenant_id,
                shop_id=self._shop.id,
                source="tiktok_shop",
                external_id=info.external_id,
                **values,
            )
            self._session.add(product)
            await self._session.flush()
        else:
            for key, value in values.items():
                setattr(product, key, value)
        for sku_info in info.skus:
            sku = (
                await self._session.execute(
                    select(ProductSku).where(
                        ProductSku.tenant_id == self._tenant_id,
                        ProductSku.product_id == product.id,
                        ProductSku.external_id == sku_info.external_id,
                    )
                )
            ).scalar_one_or_none()
            sku_values: dict[str, Any] = {
                "sku_code": sku_info.sku_code,
                "title": sku_info.title,
                "price_amount": sku_info.price,
                "currency": info.currency,
                "stock_quantity": sku_info.stock_quantity,
                "synced_at": datetime.now(UTC),
            }
            if sku is None:
                self._session.add(
                    ProductSku(
                        tenant_id=self._tenant_id,
                        product_id=product.id,
                        external_id=sku_info.external_id,
                        **sku_values,
                    )
                )
            else:
                for key, value in sku_values.items():
                    setattr(sku, key, value)
        # Flush so later handlers in the same page can look SKUs up by id.
        await self._session.flush()

    async def _sku_id(self, sku_external_id: str) -> int | None:
        return (
            await self._session.execute(
                select(ProductSku.id).where(
                    ProductSku.tenant_id == self._tenant_id,
                    ProductSku.external_id == sku_external_id,
                )
            )
        ).scalar_one_or_none()

    async def _product_id(self, product_external_id: str) -> int | None:
        return (
            await self._session.execute(
                select(Product.id).where(
                    Product.tenant_id == self._tenant_id,
                    Product.shop_id == self._shop.id,
                    Product.external_id == product_external_id,
                )
            )
        ).scalar_one_or_none()

    async def _upsert_order(self, info: OrderInfo) -> None:
        order = (
            await self._session.execute(
                select(Order).where(
                    Order.tenant_id == self._tenant_id,
                    Order.shop_id == self._shop.id,
                    Order.external_id == info.external_id,
                )
            )
        ).scalar_one_or_none()
        values = {
            "order_no": info.order_no,
            "status": info.status,
            "cancel_reason": info.cancel_reason,
            "payment_status": info.payment_status,
            "buyer_country": info.buyer_country,
            "currency": info.currency,
            "original_amount": info.original_amount,
            "ordered_at_utc": info.ordered_at_utc,
            "original_timezone": info.original_timezone,
            "synced_at": datetime.now(UTC),
        }
        if order is None:
            order = Order(
                tenant_id=self._tenant_id,
                shop_id=self._shop.id,
                external_id=info.external_id,
                **values,
            )
            self._session.add(order)
            await self._session.flush()
        else:
            for key, value in values.items():
                setattr(order, key, value)

        # Replace the order's items atomically (items can change upstream).
        for existing in (
            await self._session.execute(
                select(OrderItem).where(
                    OrderItem.tenant_id == self._tenant_id,
                    OrderItem.order_id == order.id,
                )
            )
        ).scalars():
            await self._session.delete(existing)
        for item in info.items:
            gmv = item.unit_price * item.quantity
            self._session.add(
                OrderItem(
                    tenant_id=self._tenant_id,
                    order_id=order.id,
                    product_id=await self._product_id(item.product_external_id),
                    sku_id=await self._sku_id(item.sku_external_id),
                    external_item_id=item.external_item_id,
                    quantity=item.quantity,
                    unit_price_amount=item.unit_price,
                    currency=info.currency,
                    discount_amount=item.discount,
                    platform_subsidy_amount=item.platform_subsidy,
                    item_gmv_amount=gmv,
                    item_revenue_amount=gmv - item.discount,
                )
            )

    async def _upsert_inventory(self, info: InventoryItem) -> None:
        sku_id = await self._sku_id(info.sku_external_id)
        if sku_id is None:
            return
        row = (
            await self._session.execute(
                select(Inventory).where(
                    Inventory.tenant_id == self._tenant_id,
                    Inventory.shop_id == self._shop.id,
                    Inventory.sku_id == sku_id,
                    Inventory.warehouse_code == info.warehouse_code,
                )
            )
        ).scalar_one_or_none()
        values = {
            "available_quantity": info.available_quantity,
            "reserved_quantity": info.reserved_quantity,
            "inbound_quantity": info.inbound_quantity,
            "safety_stock": info.safety_stock,
            "synced_at": datetime.now(UTC),
        }
        if row is None:
            self._session.add(
                Inventory(
                    tenant_id=self._tenant_id,
                    shop_id=self._shop.id,
                    sku_id=sku_id,
                    warehouse_code=info.warehouse_code,
                    **values,
                )
            )
        else:
            for key, value in values.items():
                setattr(row, key, value)

    async def _upsert_return(self, info: ReturnItem) -> None:
        order_id = (
            await self._session.execute(
                select(Order.id).where(
                    Order.tenant_id == self._tenant_id,
                    Order.shop_id == self._shop.id,
                    Order.external_id == info.order_external_id,
                )
            )
        ).scalar_one_or_none()
        if order_id is None:
            return
        row = (
            await self._session.execute(
                select(Return).where(
                    Return.tenant_id == self._tenant_id,
                    Return.order_id == order_id,
                    Return.external_id == info.external_id,
                )
            )
        ).scalar_one_or_none()
        values: dict[str, Any] = {
            "status": info.status,
            "reason": info.reason,
            "refund_amount": info.refund_amount,
            "currency": info.currency,
            "requested_at": info.requested_at,
            "resolved_at": info.resolved_at,
        }
        if row is None:
            self._session.add(
                Return(
                    tenant_id=self._tenant_id,
                    order_id=order_id,
                    external_id=info.external_id,
                    **values,
                )
            )
        else:
            for key, value in values.items():
                setattr(row, key, value)
