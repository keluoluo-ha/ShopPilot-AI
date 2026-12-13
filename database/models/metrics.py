"""Pre-aggregated daily metric tables.

Raw orders/items/returns stay the source of truth; these tables are a
materialized cache computed by `backend.services.metrics.aggregator` and must
always be reproducible from raw data.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, Date, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from database.models.base import Base, Money, TenantMixin, TimestampMixin


class DailyShopMetrics(TenantMixin, TimestampMixin, Base):
    __tablename__ = "daily_shop_metrics"
    __table_args__ = (
        UniqueConstraint("tenant_id", "shop_id", "metric_date", name="uq_daily_shop_metrics"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    metric_date: Mapped[date] = mapped_column(Date, nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    paid_order_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancelled_order_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    refunded_order_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gmv_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    refund_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    net_revenue_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    aov_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)


class DailyProductMetrics(TenantMixin, TimestampMixin, Base):
    __tablename__ = "daily_product_metrics"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "shop_id", "product_id", "metric_date", name="uq_daily_product_metrics"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    shop_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    product_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    metric_date: Mapped[date] = mapped_column(Date, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    order_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    gmv_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    refund_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
    net_revenue_amount: Mapped[Decimal] = mapped_column(Money, nullable=False, default=0)
