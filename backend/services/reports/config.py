"""Report configuration: schedules per tenant/market and alert thresholds."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from backend.core.config import get_settings


class ReportSchedule(BaseModel):
    tenant_id: int
    market: str
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)


class AlertThresholds(BaseModel):
    gmv_drop_pct: float = 30.0
    return_rate_pct: float = 10.0
    low_stock_threshold: int = 5


class ReportsConfig(BaseModel):
    default_timezone: str = "Asia/Bangkok"
    schedules: list[ReportSchedule] = []
    alerts: AlertThresholds = AlertThresholds()

    @classmethod
    def from_yaml(cls, path: Path) -> ReportsConfig:
        if not path.exists():
            return cls()
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls.model_validate(data)


def load_reports_config() -> ReportsConfig:
    return ReportsConfig.from_yaml(get_settings().reports_config_file)
