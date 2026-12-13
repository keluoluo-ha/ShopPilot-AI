"""PostgreSQL checkpointing for the supervisor graph.

LangGraph checkpoints every node transition keyed by `thread_id`. We use
`workflow_id` as the thread id so a workflow can be resumed or inspected.
The saver lives in its own `checkpoint` schema, created on first use.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from backend.core.config import get_settings

CHECKPOINT_SCHEMA = "checkpoint"


def _psycopg_dsn() -> str:
    """LangGraph's saver uses psycopg (sync DSN), not asyncpg."""
    url = get_settings().database_url
    return url.replace("postgresql+asyncpg://", "postgresql://")


@asynccontextmanager
async def workflow_checkpointer() -> AsyncIterator[AsyncPostgresSaver]:
    dsn = _psycopg_dsn()
    async with AsyncPostgresSaver.from_conn_string(
        dsn, pipeline=False
    ) as saver:  # pragma: no cover - needs a live database
        await saver.setup()
        yield saver


def thread_config(workflow_id: str) -> dict[str, dict[str, str]]:
    return {"configurable": {"thread_id": workflow_id}}
