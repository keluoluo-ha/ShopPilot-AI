"""Deterministic demo-data generator for the Mock TikTok Shop adapter.

All data is clearly demo data: `data_source="demo"` on every record.
Generation uses a fixed random seed and a fixed anchor time, so results are
reproducible across runs and machines.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from backend.integrations.tiktok_shop.schemas import (
    InventoryItem,
    OrderInfo,
    OrderItemInfo,
    ProductInfo,
    ReturnItem,
    ShopInfo,
    SkuInfo,
)

SEED = 20261201
ANCHOR = datetime(2026, 12, 1, tzinfo=UTC)
DAYS_OF_HISTORY = 30

SHOPS: list[ShopInfo] = [
    ShopInfo(
        external_id="demo-shop-th-001",
        name="Demo Shop Thailand",
        market="TH",
        country_code="TH",
        currency="THB",
        timezone="Asia/Bangkok",
        language="th-TH",
    ),
    ShopInfo(
        external_id="demo-shop-vn-001",
        name="Demo Shop Vietnam",
        market="VN",
        country_code="VN",
        currency="VND",
        timezone="Asia/Ho_Chi_Minh",
        language="vi-VN",
    ),
]

# Typical price ranges per market (demo values, not real market data).
PRICE_RANGE = {
    "TH": (Decimal("199.00"), Decimal("1299.00")),
    "VN": (Decimal("129000"), Decimal("899000")),
}

CATEGORIES = ["beauty", "home", "fashion", "electronics", "food"]
CATEGORY_LABELS = ["Beauty Blender", "Storage Box", "Cotton Shirt", "USB Fan", "Snack Set"]


def _rng(shop_id: str) -> random.Random:
    return random.Random(f"{SEED}:{shop_id}")


def generate_products(shop: ShopInfo, count: int = 12) -> list[ProductInfo]:
    rng = _rng(shop.external_id)
    low, high = PRICE_RANGE[shop.market]
    products: list[ProductInfo] = []
    for i in range(count):
        cat_idx = i % len(CATEGORIES)
        price = (low + (high - low) * Decimal(rng.random())).quantize(Decimal("0.01"))
        sku_count = rng.randint(1, 3)
        skus = [
            SkuInfo(
                external_id=f"{shop.external_id}-p{i:03d}-s{j}",
                sku_code=f"SKU-{i:03d}-{j}",
                title=f"{CATEGORY_LABELS[cat_idx]} variant {j + 1}",
                price=price,
                stock_quantity=rng.randint(0, 200),
            )
            for j in range(sku_count)
        ]
        products.append(
            ProductInfo(
                external_id=f"{shop.external_id}-p{i:03d}",
                title=f"{CATEGORY_LABELS[cat_idx]} #{i + 1}",
                category_id=CATEGORIES[cat_idx],
                price=price,
                currency=shop.currency,
                skus=skus,
            )
        )
    return products


def generate_orders(
    shop: ShopInfo, products: list[ProductInfo], days: int = DAYS_OF_HISTORY
) -> list[OrderInfo]:
    rng = _rng(f"{shop.external_id}:orders")
    orders: list[OrderInfo] = []
    order_seq = 0
    for day_offset in range(days, 0, -1):
        day = ANCHOR - timedelta(days=day_offset)
        # Slight weekly seasonality plus noise.
        weekday_factor = 1.25 if day.weekday() in (4, 5) else 1.0
        daily_orders = max(1, int(rng.randint(4, 10) * weekday_factor))
        for _ in range(daily_orders):
            order_seq += 1
            product = rng.choice(products)
            sku = rng.choice(product.skus)
            qty = rng.randint(1, 3)
            status = "COMPLETED"
            cancel_reason = None
            roll = rng.random()
            if roll < 0.08:
                status = "CANCELLED"
                cancel_reason = "buyer_cancel"
            elif roll < 0.14:
                status = "REFUNDED"
            unit_price = sku.price
            amount = (unit_price * qty).quantize(Decimal("0.01"))
            ordered_at = day + timedelta(hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
            orders.append(
                OrderInfo(
                    external_id=f"{shop.external_id}-o{order_seq:05d}",
                    order_no=f"{shop.market}{order_seq:06d}",
                    status=status,
                    cancel_reason=cancel_reason,
                    buyer_country=shop.country_code,
                    currency=shop.currency,
                    original_amount=amount,
                    ordered_at_utc=ordered_at,
                    original_timezone=shop.timezone,
                    items=[
                        OrderItemInfo(
                            external_item_id=f"{shop.external_id}-o{order_seq:05d}-i1",
                            product_external_id=product.external_id,
                            sku_external_id=sku.external_id,
                            quantity=qty,
                            unit_price=unit_price,
                        )
                    ],
                )
            )
    return orders


def generate_inventory(products: list[ProductInfo]) -> list[InventoryItem]:
    items: list[InventoryItem] = []
    for product in products:
        for sku in product.skus:
            items.append(
                InventoryItem(
                    sku_external_id=sku.external_id,
                    product_external_id=product.external_id,
                    available_quantity=sku.stock_quantity,
                    safety_stock=10,
                )
            )
    return items


def generate_returns(shop: ShopInfo, orders: list[OrderInfo]) -> list[ReturnItem]:
    returns: list[ReturnItem] = []
    for order in orders:
        if order.status != "REFUNDED":
            continue
        returns.append(
            ReturnItem(
                external_id=f"{order.external_id}-r1",
                order_external_id=order.external_id,
                status="REFUNDED",
                reason="quality_issue",
                refund_amount=order.original_amount,
                currency=order.currency,
                requested_at=order.ordered_at_utc + timedelta(days=2),
                resolved_at=order.ordered_at_utc + timedelta(days=5),
            )
        )
    return returns
