"""Idempotent demo seed: TH and VN shops with products, orders, inventory.

Run with:  python -m database.seeds.seed_demo
Uses upsert keys so re-running never duplicates rows. All rows are demo data.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.db import dispose_engine, get_session_factory
from backend.integrations.tiktok_shop.fixtures import demo_data
from backend.integrations.tiktok_shop.mock import MockTikTokShopAdapter
from database.models.ecommerce import Inventory, Order, OrderItem, Product, ProductSku, Return
from database.models.identity import Shop, Tenant
from database.repositories.base import ProductRepository, ShopRepository

TENANT_SLUG = "demo-tenant"


async def _get_or_create_tenant(session: AsyncSession) -> Tenant:
    tenant = (
        await session.execute(select(Tenant).where(Tenant.slug == TENANT_SLUG))
    ).scalar_one_or_none()
    if tenant is None:
        tenant = Tenant(name="Demo Tenant", slug=TENANT_SLUG)
        session.add(tenant)
        await session.flush()
    return tenant


async def _upsert_shop(session: AsyncSession, tenant_id: int, info) -> Shop:  # type: ignore[no-untyped-def]
    shops = ShopRepository(session, tenant_id)
    existing = await shops.get_by_platform_id(info.external_id)
    if existing is not None:
        return existing
    shop = Shop(
        tenant_id=tenant_id,
        platform="tiktok_shop",
        platform_shop_id=info.external_id,
        name=info.name,
        market=info.market,
        country_code=info.country_code,
        currency=info.currency,
        timezone=info.timezone,
        language=info.language,
        authorization_status="authorized",
        data_source="demo",
    )
    session.add(shop)
    await session.flush()
    return shop


async def _upsert_product(session: AsyncSession, tenant_id: int, shop_id: int, info) -> Product:  # type: ignore[no-untyped-def]
    products = ProductRepository(session, tenant_id)
    product = await products.upsert_by_external(
        shop_id=shop_id,
        source="tiktok_shop",
        external_id=info.external_id,
        values={
            "title": info.title,
            "category_id": info.category_id,
            "status": info.status,
            "currency": info.currency,
            "price_amount": info.price,
        },
    )
    # Upsert SKUs (idempotent by external id).
    for sku_info in info.skus:
        sku = (
            await session.execute(
                select(ProductSku).where(
                    ProductSku.tenant_id == tenant_id,
                    ProductSku.product_id == product.id,
                    ProductSku.external_id == sku_info.external_id,
                )
            )
        ).scalar_one_or_none()
        if sku is None:
            sku = ProductSku(
                tenant_id=tenant_id,
                product_id=product.id,
                external_id=sku_info.external_id,
                sku_code=sku_info.sku_code,
                title=sku_info.title,
                price_amount=sku_info.price,
                currency=info.currency,
                stock_quantity=sku_info.stock_quantity,
            )
            session.add(sku)
    await session.flush()
    return product


async def _upsert_order(session: AsyncSession, tenant_id: int, shop: Shop, info) -> None:  # type: ignore[no-untyped-def]
    existing = (
        await session.execute(
            select(Order).where(
                Order.tenant_id == tenant_id,
                Order.shop_id == shop.id,
                Order.external_id == info.external_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return
    order = Order(
        tenant_id=tenant_id,
        shop_id=shop.id,
        external_id=info.external_id,
        order_no=info.order_no,
        status=info.status,
        cancel_reason=info.cancel_reason,
        payment_status=info.payment_status,
        buyer_country=info.buyer_country,
        currency=info.currency,
        original_amount=info.original_amount,
        ordered_at_utc=info.ordered_at_utc,
        original_timezone=info.original_timezone,
    )
    session.add(order)
    await session.flush()
    for item in info.items:
        session.add(
            OrderItem(
                tenant_id=tenant_id,
                order_id=order.id,
                external_item_id=item.external_item_id,
                quantity=item.quantity,
                unit_price_amount=item.unit_price,
                currency=info.currency,
                discount_amount=item.discount,
                platform_subsidy_amount=item.platform_subsidy,
                item_gmv_amount=item.unit_price * item.quantity,
                item_revenue_amount=item.unit_price * item.quantity - item.discount,
            )
        )


async def run_seed() -> dict[str, int]:
    adapter = MockTikTokShopAdapter()
    counts = {"shops": 0, "products": 0, "orders": 0, "inventory": 0, "returns": 0}
    async with get_session_factory()() as session:
        tenant = await _get_or_create_tenant(session)
        for shop_ref in demo_data.SHOPS:
            info = await adapter.get_shop_info(shop_ref.external_id)
            shop = await _upsert_shop(session, tenant.id, info)
            counts["shops"] += 1

            products = await adapter.list_products(info.external_id, limit=100)
            for product_info in products.items:
                await _upsert_product(session, tenant.id, shop.id, product_info)
                counts["products"] += 1

            inventory = await adapter.list_inventory(info.external_id, limit=100)
            for inv in inventory.items:
                # Inventory rows need a sku_id; look it up by external id.
                sku = (
                    await session.execute(
                        select(ProductSku).where(
                            ProductSku.tenant_id == tenant.id,
                            ProductSku.external_id == inv.sku_external_id,
                        )
                    )
                ).scalar_one_or_none()
                if sku is None:
                    continue
                exists = (
                    await session.execute(
                        select(Inventory.id).where(
                            Inventory.tenant_id == tenant.id,
                            Inventory.shop_id == shop.id,
                            Inventory.sku_id == sku.id,
                            Inventory.warehouse_code == inv.warehouse_code,
                        )
                    )
                ).first()
                if exists is None:
                    session.add(
                        Inventory(
                            tenant_id=tenant.id,
                            shop_id=shop.id,
                            sku_id=sku.id,
                            warehouse_code=inv.warehouse_code,
                            available_quantity=inv.available_quantity,
                            safety_stock=inv.safety_stock,
                        )
                    )
                    counts["inventory"] += 1

            orders = await adapter.list_orders(info.external_id, limit=1000)
            for order_info in orders.items:
                await _upsert_order(session, tenant.id, shop, order_info)
                counts["orders"] += 1

            returns = await adapter.list_returns(info.external_id, limit=1000)
            for return_info in returns.items:
                order_id = (
                    await session.execute(
                        select(Order.id).where(
                            Order.tenant_id == tenant.id,
                            Order.shop_id == shop.id,
                            Order.external_id == return_info.order_external_id,
                        )
                    )
                ).scalar_one_or_none()
                if order_id is None:
                    continue
                exists = (
                    await session.execute(
                        select(Return.id).where(
                            Return.tenant_id == tenant.id,
                            Return.order_id == order_id,
                            Return.external_id == return_info.external_id,
                        )
                    )
                ).first()
                if exists is None:
                    session.add(
                        Return(
                            tenant_id=tenant.id,
                            order_id=order_id,
                            external_id=return_info.external_id,
                            status=return_info.status,
                            reason=return_info.reason,
                            refund_amount=return_info.refund_amount,
                            currency=return_info.currency,
                            requested_at=return_info.requested_at,
                            resolved_at=return_info.resolved_at,
                        )
                    )
                    counts["returns"] += 1
        await session.commit()
    await dispose_engine()
    return counts


if __name__ == "__main__":
    print(asyncio.run(run_seed()))
