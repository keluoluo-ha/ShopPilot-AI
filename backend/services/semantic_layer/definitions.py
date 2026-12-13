"""Semantic layer: declarative metric definitions compiled to SQL views.

A metric definition is data (YAML), not code:

    name: gmv
    label: 成交总额
    description: Paid GMV including platform subsidy.
    schema: sales
    view: order_daily
    expression: SUM(oi.item_gmv_amount)
    from_sql: orders o JOIN order_items oi ON oi.order_id = o.id
    grain: [metric_date, tenant_id, shop_id]
    where:
      - o.status <> 'CANCELLED'
    source_tables: [orders, order_items]

`python -m backend.services.semantic_layer.compiler` regenerates the views.
Every definition must be reviewed: the SQL it compiles to is what agents run.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, Field, field_validator

GrainName = Literal[
    "metric_date",
    "tenant_id",
    "shop_id",
    "product_id",
    "category_id",
    "order_status",
    "currency",
]


class MetricDefinition(BaseModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    label: str
    description: str = ""
    schema_name: str = Field(default="semantic", alias="schema")
    view: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    expression: str
    from_sql: str
    grain: list[GrainName]
    where: list[str] = Field(default_factory=list)
    source_tables: list[str] = Field(default_factory=list)

    model_config = {"populate_by_name": True}

    @field_validator("expression", "from_sql", "where")
    @classmethod
    def _no_statement_chaining(cls, value: str | list[str]) -> str | list[str]:
        # Definitions are trusted config, but never allow multiple statements.
        texts = [value] if isinstance(value, str) else value
        for text in texts:
            if ";" in text or "--" in text or "/*" in text:
                raise ValueError("Metric SQL fragments must be single statements")
        return value

    @property
    def qualified_view(self) -> str:
        return f"{self.schema_name}.{self.view}"


def load_metric_files(directory: Path) -> list[MetricDefinition]:
    if not directory.exists():
        return []
    metrics: list[MetricDefinition] = []
    for file in sorted(directory.glob("*.yaml")):
        data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        for raw in data.get("metrics", []):
            metrics.append(MetricDefinition.model_validate(raw))
    names = [m.name for m in metrics]
    duplicates = {n for n in names if names.count(n) > 1}
    if duplicates:
        raise ValueError(f"Duplicate metric names: {sorted(duplicates)}")
    return metrics
