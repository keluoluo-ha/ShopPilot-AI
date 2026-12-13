"""Typed DTOs for the TikTok Shop integration boundary."""

from datetime import datetime
from decimal import Decimal
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

DATA_SOURCE_DEMO = "demo"
DATA_SOURCE_PLATFORM = "platform"


class ShopInfo(BaseModel):
    external_id: str
    name: str
    market: str
    country_code: str
    currency: str
    timezone: str
    language: str
    data_source: str = DATA_SOURCE_DEMO


class ProductInfo(BaseModel):
    external_id: str
    title: str
    category_id: str | None = None
    status: str = "active"
    price: Decimal
    currency: str
    image_url: str | None = None
    skus: list["SkuInfo"] = Field(default_factory=list)
    data_source: str = DATA_SOURCE_DEMO


class SkuInfo(BaseModel):
    external_id: str
    sku_code: str
    title: str
    price: Decimal
    stock_quantity: int = 0


class OrderItemInfo(BaseModel):
    external_item_id: str
    product_external_id: str
    sku_external_id: str
    quantity: int
    unit_price: Decimal
    discount: Decimal = Decimal("0")
    platform_subsidy: Decimal = Decimal("0")


class OrderInfo(BaseModel):
    external_id: str
    order_no: str
    status: str
    payment_status: str = "paid"
    cancel_reason: str | None = None
    buyer_country: str | None = None
    currency: str
    original_amount: Decimal
    ordered_at_utc: datetime
    original_timezone: str
    items: list[OrderItemInfo] = Field(default_factory=list)
    data_source: str = DATA_SOURCE_DEMO


class InventoryItem(BaseModel):
    sku_external_id: str
    product_external_id: str
    warehouse_code: str = "default"
    available_quantity: int
    reserved_quantity: int = 0
    inbound_quantity: int = 0
    safety_stock: int = 0


class ReturnItem(BaseModel):
    external_id: str
    order_external_id: str
    status: str
    reason: str | None = None
    refund_amount: Decimal = Decimal("0")
    currency: str
    requested_at: datetime | None = None
    resolved_at: datetime | None = None


class Page(BaseModel, Generic[T]):
    """Generic cursor page. `next_cursor` is None on the last page."""

    items: list[T]
    next_cursor: str | None = None
    total: int | None = None


ProductInfo.model_rebuild()
