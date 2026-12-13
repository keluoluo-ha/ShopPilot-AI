"""Ecommerce domain models (minimal Phase 1 set)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database.models.base import (
    Base,
    ExchangeRate,
    Money,
    TenantMixin,
    TimestampMixin,
)


class Product(TenantMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "shop_id", "source", "external_id", name="uq_products_scope_external"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("shops.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="tiktok_shop")
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    price_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    image_url: Mapped[str | None] = mapped_column(Text)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProductSku(TenantMixin, TimestampMixin, Base):
    __tablename__ = "product_skus"
    __table_args__ = (
        UniqueConstraint("tenant_id", "product_id", "external_id", name="uq_skus_product_external"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("products.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    sku_code: Mapped[str | None] = mapped_column(String(128))
    title: Mapped[str | None] = mapped_column(String(512))
    price_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(TenantMixin, TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("tenant_id", "shop_id", "external_id", name="uq_orders_scope_external"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("shops.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    order_no: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    payment_status: Mapped[str] = mapped_column(String(32), nullable=False, default="paid")
    buyer_country: Mapped[str | None] = mapped_column(String(2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    original_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    fx_rate: Mapped[Decimal | None] = mapped_column(ExchangeRate)
    fx_source: Mapped[str | None] = mapped_column(String(64))
    converted_amount: Mapped[Decimal | None] = mapped_column(Money)
    converted_currency: Mapped[str | None] = mapped_column(String(3))
    ordered_at_utc: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ordered_at_original: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    original_timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrderItem(TenantMixin, Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orders.id"), nullable=False)
    product_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("products.id"))
    sku_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("product_skus.id"))
    external_item_id: Mapped[str | None] = mapped_column(String(128))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    discount_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    platform_subsidy_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    item_gmv_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    item_revenue_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default="now()"
    )


class Inventory(TenantMixin, TimestampMixin, Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "shop_id", "sku_id", "warehouse_code", name="uq_inventory_scope"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("shops.id"), nullable=False)
    sku_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("product_skus.id"), nullable=False)
    warehouse_code: Mapped[str] = mapped_column(String(64), nullable=False, default="default")
    available_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reserved_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inbound_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    safety_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Return(TenantMixin, TimestampMixin, Base):
    __tablename__ = "returns"
    __table_args__ = (
        UniqueConstraint("tenant_id", "order_id", "external_id", name="uq_returns_order_external"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("orders.id"), nullable=False)
    external_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    refund_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
