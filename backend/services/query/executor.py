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


def tenant_wrapped_sql(sql: str, *, tenant_param: str = "tenant_id") -> str:
    """Wrap the query so only the caller tenant's rows are visible."""
    return f"SELECT * FROM (\n{sql}\n) AS user_query\nWHERE {tenant_param} = :{tenant_param}"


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
        wrapped = tenant_wrapped_sql(statement)

        await self._session.execute(
            text("SELECT set_config('statement_timeout', :timeout, true)"),
            {"timeout": f"{self._timeout_ms}ms"},
        )
        try:
            result = await self._session.execute(
                text(wrapped + f"\nLIMIT {row_limit + 1}"), {"tenant_id": self._tenant_id}
            )
        except DBAPIError as exc:
            raise ValidationError(f"Query failed: {exc.orig}") from exc

        rows = [dict(row._mapping) for row in result.fetchall()]  # noqa: SLF001
        truncated = len(rows) > row_limit
        rows = rows[:row_limit]
        columns = list(result.keys())
        return QueryResult(rows=rows, row_count=len(rows), truncated=truncated, columns=columns)
