"""Metric aggregation: raw orders/returns -> daily metric tables."""

from backend.services.metrics.aggregator import (
    aggregate_range,
    aggregate_shop_day,
    compute_shop_day,
    day_bounds_utc,
)

__all__ = ["aggregate_shop_day", "aggregate_range", "compute_shop_day", "day_bounds_utc"]
