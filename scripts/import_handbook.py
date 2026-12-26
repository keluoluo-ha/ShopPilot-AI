"""Import the TK operations handbook into PostgreSQL knowledge tables.

Usage:
    python -m scripts.import_handbook --tenant-id 1
    python -m scripts.import_handbook --tenant-id 1 --path docs/knowledge/TK运营手册.md

Requires: alembic upgrade head (knowledge tables) and a reachable PostgreSQL.
Runtime search afterwards reads only PostgreSQL via search_knowledge.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from backend.core.config import get_settings
from backend.core.db import dispose_engine, get_session_factory
from backend.services.knowledge import import_handbook


async def _main() -> int:
    parser = argparse.ArgumentParser(description="Import handbook into PostgreSQL")
    parser.add_argument("--tenant-id", type=int, default=1)
    parser.add_argument("--path", type=Path, default=None)
    args = parser.parse_args()

    path = args.path or get_settings().handbook_path
    if not path.exists():
        parser.error(f"handbook not found: {path}")
    try:
        async with get_session_factory()() as session:
            result = await import_handbook(session, tenant_id=args.tenant_id, path=path)
            await session.commit()
    finally:
        await dispose_engine()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
