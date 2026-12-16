"""Read-only query executor for agent-generated SQL.

Defense in depth:
1. Statement must be a single SELECT (no writes, no DDL, no comments).
2. Every referenced relation must be on the whitelist (semantic views only).
3. The query is wrapped so the tenant filter is enforced by the database:
   only rows whose tenant_id matches the caller's tenant are visible.
4. LIMIT is enforced, and a statement timeout bounds runtime.

Agents never receive raw SQL access - they call `execute(metric_sql)` and only
whitelisted semantic views are reachable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.errors import PermissionError, ValidationError

DEFAULT_ROW_LIMIT = 500
MAX_ROW_LIMIT = 5_000
DEFAULT_TIMEOUT_MS = 5_000

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|merge|call|do|"
    r"execute|set|reset|vacuum|analyze|into)\b",
    re.IGNORECASE,
)
_COMMENT = re.compile(r"(--|/\*)")
_TABLE_REF = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][\w.]*)", re.IGNORECASE)


@dataclass(frozen=True)
class QueryResult:
    rows: list[dict[str, Any]]
    row_count: int
    truncated: bool
    columns: list[str]


def _strip_trailing_semicolon(sql: str) -> str:
    return sql.strip().rstrip(";").strip()


def validate_sql(sql: str, allowed_views: set[str]) -> str:
    statement = _strip_trailing_semicolon(sql)
    if not statement:
        raise ValidationError("SQL is empty")
    if _COMMENT.search(statement):
        raise ValidationError("SQL comments are not allowed")
    if ";" in statement:
        raise ValidationError("Only a single statement is allowed")
    lowered = statement.lstrip().lower()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        raise ValidationError("Only SELECT statements are allowed")
    if _FORBIDDEN.search(statement):
        raise ValidationError("SQL contains a forbidden keyword")
    referenced = {match.group(1).lower() for match in _TABLE_REF.finditer(statement)}
    normalized_allowed = {view.lower() for view in allowed_views}
    # Accept both `semantic.view` and bare `view` when the view is whitelisted.
    bare_allowed = {view.split(".")[-1] for view in normalized_allowed}
    for ref in referenced:
        if ref not in normalized_allowed and ref not in bare_allowed:
            raise PermissionError(f"Relation '{ref}' is not a whitelisted semantic view")
    return statement


def enforce_limit(sql: str, limit: int) -> int:
    if limit < 1:
        raise ValidationError("limit must be >= 1")
    return min(limit, MAX_ROW_LIMIT)


def tenant_wrapped_sql(
    sql: str, *, allowed_views: set[str] | None = None, tenant_param: str = "tenant_id"
) -> str:
    """Enforce tenant isolation by rewriting every whitelisted relation.

    Each `FROM/JOIN <view>` becomes `(SELECT * FROM <view> WHERE tenant_id = :tenant_id)
    AS <alias>`. The filter runs inside the view scan, so aggregation, GROUP BY,
    joins and CTEs all stay valid, and a query can never see another tenant's
    rows even if it never mentions the tenant column itself.
    """
    inner = _strip_trailing_semicolon(sql)
    views = {v.lower() for v in (allowed_views or set())}
    bare_views = {v.split(".")[-1] for v in views}
    alias_counter = 0

    def replace(match: re.Match[str]) -> str:
        nonlocal alias_counter
        keyword, relation = match.group(1), match.group(2)
        if relation.lower() not in views and relation.lower() not in bare_views:
            return match.group(0)
        alias_counter += 1
        alias = f"_tenant_scope_{alias_counter}"
        return (
            f"{keyword} (SELECT * FROM {relation} WHERE {tenant_param} = :{tenant_param}) "
            f"AS {alias}"
        )

    rewritten = re.sub(
        r"\b(from|join)\s+([a-zA-Z_][\w.]*)", replace, inner, flags=re.IGNORECASE
    )
    return rewritten


class ReadOnlyQueryExecutor:
    def __init__(
        self,
        session: AsyncSession,
        *,
        tenant_id: int,
        allowed_views: set[str],
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
    ) -> None:
        self._session = session
        self._tenant_id = tenant_id
        self._allowed_views = allowed_views
        self._timeout_ms = timeout_ms

    async def execute(self, sql: str, *, limit: int = DEFAULT_ROW_LIMIT) -> QueryResult:
        statement = validate_sql(sql, self._allowed_views)
        row_limit = enforce_limit(sql, limit)
        scoped = tenant_wrapped_sql(statement, allowed_views=self._allowed_views)

        await self._session.execute(
            text("SELECT set_config('statement_timeout', :timeout, true)"),
            {"timeout": f"{self._timeout_ms}ms"},
        )
        try:
            # LIMIT is applied outside the user statement so an existing LIMIT
            # inside it never produces invalid double-LIMIT SQL.
            limited = f"SELECT * FROM (\n{scoped}\n) AS _limited\nLIMIT {row_limit + 1}"
            result = await self._session.execute(
                text(limited), {"tenant_id": self._tenant_id}
            )
        except DBAPIError as exc:
            raise ValidationError(f"Query failed: {exc.orig}") from exc

        rows = [dict(row._mapping) for row in result.fetchall()]  # noqa: SLF001
        truncated = len(rows) > row_limit
        rows = rows[:row_limit]
        columns = list(result.keys())
        return QueryResult(rows=rows, row_count=len(rows), truncated=truncated, columns=columns)
