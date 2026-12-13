"""Compile metric definitions into SQL views in the `semantic` schema.

Run:  python -m backend.services.semantic_layer.compiler [--print]

The `semantic` schema is created by the Alembic migration. Views are
regenerated with CREATE OR REPLACE, so re-running is safe.
"""

from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict

from sqlalchemy import text

from backend.core.db import dispose_engine, get_engine
from backend.services.semantic_layer.definitions import MetricDefinition
from backend.services.semantic_layer.registry import get_registry


def compile_view(metric: MetricDefinition) -> str:
    grain = ", ".join(metric.grain)
    where = ""
    if metric.where:
        where = "\nWHERE " + "\n  AND ".join(metric.where)
    return (
        f"CREATE OR REPLACE VIEW {metric.qualified_view} AS\n"
        f"SELECT {grain},\n"
        f"       {metric.expression} AS {metric.name}\n"
        f"FROM {metric.from_sql}"
        f"{where}\n"
        f"GROUP BY {grain}"
    )


def group_by_view(metrics: list[MetricDefinition]) -> dict[str, list[MetricDefinition]]:
    """Metrics sharing a view are combined into one SELECT."""
    grouped: dict[str, list[MetricDefinition]] = defaultdict(list)
    for metric in metrics:
        grouped[metric.qualified_view].append(metric)
    return grouped


def compile_view_sql(view: str, metrics: list[MetricDefinition]) -> str:
    first = metrics[0]
    grains = list(dict.fromkeys(g for m in metrics for g in m.grain))
    if any(set(m.grain) != set(grains) for m in metrics):
        raise ValueError(
            f"Metrics in {view} must share the same grain (got {[m.grain for m in metrics]})"
        )
    if any(m.from_sql != first.from_sql for m in metrics):
        raise ValueError(f"Metrics in {view} must share the same FROM clause")
    where_clauses = list(dict.fromkeys(w for m in metrics for w in m.where))

    grain = ", ".join(grains)
    select_lines = [grain] + [f"{m.expression} AS {m.name}" for m in metrics]
    select_sql = ",\n       ".join(select_lines)
    where = ""
    if where_clauses:
        where = "\nWHERE " + "\n  AND ".join(where_clauses)
    return (
        f"CREATE OR REPLACE VIEW {view} AS\n"
        f"SELECT {select_sql}\n"
        f"FROM {first.from_sql}"
        f"{where}\n"
        f"GROUP BY {grain}"
    )


def compiled_statements() -> list[str]:
    registry = get_registry()
    statements = []
    for view, metrics in group_by_view(registry.all()).items():
        statements.append(compile_view_sql(view, metrics))
    return statements


async def apply_views() -> int:
    statements = compiled_statements()
    engine = get_engine()
    async with engine.begin() as connection:
        await connection.execute(text("CREATE SCHEMA IF NOT EXISTS semantic"))
        for statement in statements:
            await connection.execute(text(statement))
    await dispose_engine()
    return len(statements)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compile semantic views")
    parser.add_argument("--print", dest="print_only", action="store_true")
    args = parser.parse_args()
    if args.print_only:
        print(";\n\n".join(compiled_statements()) + ";")
        return
    print(f"Applied {asyncio.run(apply_views())} semantic views")


if __name__ == "__main__":
    main()
