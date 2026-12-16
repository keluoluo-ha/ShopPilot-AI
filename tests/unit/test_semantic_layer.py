"""Tests for semantic layer definitions, compilation and query safety."""

from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]

from backend.core.errors import PermissionError, ValidationError
from backend.services.query.executor import validate_sql
from backend.services.semantic_layer.compiler import compile_view_sql, compiled_statements
from backend.services.semantic_layer.definitions import MetricDefinition, load_metric_files
from backend.services.semantic_layer.registry import MetricRegistry, get_registry

ALLOWED = {"semantic.order_daily", "semantic.returns_daily"}


# ------------------------------------------------------------- definitions
def test_project_metrics_load() -> None:
    registry = get_registry()
    names = {m.name for m in registry.all()}
    assert {"gmv", "paid_orders", "units_sold", "net_revenue"} <= names
    assert "semantic.order_daily" in registry.views()


def test_duplicate_metric_names_rejected(tmp_path: Path) -> None:
    raw = {
        "metrics": [
            {
                "name": "same",
                "label": "a",
                "schema": "semantic",
                "view": "v",
                "expression": "SUM(x)",
                "from_sql": "t",
                "grain": ["tenant_id"],
            },
            {
                "name": "same",
                "label": "b",
                "schema": "semantic",
                "view": "v",
                "expression": "SUM(y)",
                "from_sql": "t",
                "grain": ["tenant_id"],
            },
        ]
    }
    (tmp_path / "dup.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        load_metric_files(tmp_path)


def test_statement_chaining_rejected() -> None:
    with pytest.raises(ValueError):
        MetricDefinition(
            name="bad",
            label="bad",
            schema="semantic",
            view="v",
            expression="SUM(x); DROP TABLE users",
            from_sql="t",
            grain=["tenant_id"],
        )


# ------------------------------------------------------------- compilation
def test_compiled_views_share_grain_and_from() -> None:
    statements = compiled_statements()
    assert len(statements) == 2
    order_view = next(s for s in statements if "semantic.order_daily" in s)
    assert "AS gmv" in order_view
    assert "AS paid_orders" in order_view
    assert "FROM (SELECT o.tenant_id" in order_view
    assert "GROUP BY tenant_id, shop_id, metric_date, currency" in order_view


def test_mismatched_grain_rejected() -> None:
    base = dict(
        name="m1",
        label="m1",
        schema="semantic",
        view="v",
        expression="SUM(x)",
        from_sql="t",
        grain=["tenant_id"],
    )
    other = dict(base, name="m2", grain=["tenant_id", "shop_id"])
    with pytest.raises(ValueError, match="grain"):
        compile_view_sql("semantic.v", [MetricDefinition(**base), MetricDefinition(**other)])


def test_registry_get_unknown_metric() -> None:
    registry = MetricRegistry([])
    with pytest.raises(KeyError):
        registry.get("nope")


# ------------------------------------------------------------- query safety
def test_select_on_whitelisted_view_allowed() -> None:
    sql = "SELECT shop_id, gmv FROM semantic.order_daily"
    assert validate_sql(sql, ALLOWED).startswith("SELECT")


def test_bare_view_name_allowed() -> None:
    assert validate_sql("SELECT * FROM order_daily", ALLOWED)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM semantic.order_daily",
        "UPDATE semantic.order_daily SET gmv = 0",
        "SELECT 1; DROP TABLE orders",
        "SELECT * FROM orders",
        "SELECT * FROM users",
        "SELECT * FROM semantic.order_daily -- comment",
        "WITH x AS (DELETE FROM orders RETURNING *) SELECT * FROM x",
    ],
)
def test_unsafe_sql_rejected(sql: str) -> None:
    with pytest.raises((ValidationError, PermissionError)):
        validate_sql(sql, ALLOWED)


def test_empty_sql_rejected() -> None:
    with pytest.raises(ValidationError):
        validate_sql("   ", ALLOWED)


# ------------------------------------------------------------- tenant wrapping
def test_every_view_reference_is_tenant_scoped() -> None:
    from backend.services.query.executor import tenant_wrapped_sql

    scoped = tenant_wrapped_sql(
        "SELECT metric_date, gmv FROM semantic.order_daily", allowed_views=ALLOWED
    )
    assert (
        "FROM (SELECT * FROM semantic.order_daily WHERE tenant_id = :tenant_id)"
        in scoped
    )


def test_group_by_query_keeps_shape() -> None:
    from backend.services.query.executor import tenant_wrapped_sql

    sql = "SELECT currency, SUM(gmv) AS gmv FROM semantic.order_daily GROUP BY currency"
    scoped = tenant_wrapped_sql(sql, allowed_views=ALLOWED)
    assert "GROUP BY currency" in scoped
    assert scoped.count("WHERE tenant_id = :tenant_id") == 1


def test_join_scopes_both_relations() -> None:
    from backend.services.query.executor import tenant_wrapped_sql

    sql = (
        "SELECT o.metric_date, r.refund_amount FROM semantic.order_daily o "
        "JOIN semantic.returns_daily r ON r.metric_date = o.metric_date"
    )
    scoped = tenant_wrapped_sql(sql, allowed_views=ALLOWED)
    assert scoped.count("WHERE tenant_id = :tenant_id") == 2


def test_cte_body_is_scoped() -> None:
    from backend.services.query.executor import tenant_wrapped_sql

    sql = "WITH x AS (SELECT gmv FROM semantic.order_daily) SELECT SUM(gmv) FROM x"
    scoped = tenant_wrapped_sql(sql, allowed_views=ALLOWED)
    assert "SELECT * FROM semantic.order_daily WHERE tenant_id = :tenant_id" in scoped


@pytest.mark.asyncio
async def test_executor_keeps_user_limit_valid() -> None:
    """A LIMIT inside the user query must not produce double-LIMIT SQL."""
    from unittest.mock import AsyncMock, MagicMock

    from backend.services.query.executor import ReadOnlyQueryExecutor

    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock(fetchall=lambda: [], keys=lambda: []))
    executor = ReadOnlyQueryExecutor(session, tenant_id=1, allowed_views=ALLOWED)
    await executor.execute("SELECT gmv FROM semantic.order_daily LIMIT 20", limit=100)

    executed = [call.args[0] for call in session.execute.call_args_list]
    compiled = [str(statement) for statement in executed]
    assert any("LIMIT 20" in sql for sql in compiled)
    # The user LIMIT stays inside a subquery; the enforced limit is the outer one.
    final = compiled[-1]
    assert final.endswith("LIMIT 101")
    assert "LIMIT 20\n) AS _limited" in final
