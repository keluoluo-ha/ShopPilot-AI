"""Unit checks for supervisor intent time-range normalization."""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo
from typing import Any

import pytest

from backend.orchestration.state import Intent, new_state
from backend.orchestration.supervisor import GraphRuntime, make_nodes


class _FakeRouter:
    def __init__(self, intent: Intent) -> None:
        self.intent = intent

    async def chat(self, *args: Any, **kwargs: Any) -> Any:
        class _Reply:
            content = json.dumps(self.intent.model_dump(mode="json"))

        return _Reply()


class _FakeSession:
    async def scalar(self, *args: Any, **kwargs: Any) -> str:
        return "Asia/Bangkok"


@pytest.mark.asyncio
async def test_relative_month_applies_to_non_finance_queries() -> None:
    events: list[dict[str, Any]] = []
    runtime = GraphRuntime(
        router=_FakeRouter(  # type: ignore[arg-type]
            Intent(
                task_type="comprehensive_analysis",
                confidence=0.9,
                time_range={"start": "2026-04-01", "end": "2026-04-27"},  # type: ignore[arg-type]
            )
        ),
        gateway=None,  # type: ignore[arg-type]
        session=_FakeSession(),  # type: ignore[arg-type]
        event_sink=lambda event, payload: _async_record(events, event, payload),  # type: ignore[arg-type]
    )
    state = new_state(
        workflow_id="wf_test",
        tenant_id=1,
        shop_id=1,
        user_query="分析本月 GMV 趋势、退货风险，并给出内容运营建议",
    )
    result = await make_nodes(runtime)["intent_parse"](state)
    today = datetime.now(ZoneInfo("Asia/Bangkok")).date()
    assert result["intent"]["time_range"] == {"start": today.replace(day=1).isoformat(), "end": today.isoformat()}
    assert result["intent"]["task_type"] == "comprehensive_analysis"


def _record(events: list[dict[str, Any]], event: str, payload: dict[str, Any]) -> None:
    events.append({"event": event, "payload": payload})


async def _async_record(
    events: list[dict[str, Any]], event: str, payload: dict[str, Any]
) -> None:
    _record(events, event, payload)


@pytest.mark.asyncio
async def test_explicit_dates_still_override_relative_term() -> None:
    runtime = GraphRuntime(
        router=_FakeRouter(  # type: ignore[arg-type]
            Intent(
                task_type="finance_analysis",
                confidence=0.9,
                time_range={"start": "2026-04-01", "end": "2026-04-27"},  # type: ignore[arg-type]
            )
        ),
        gateway=None,  # type: ignore[arg-type]
        session=_FakeSession(),  # type: ignore[arg-type]
    )
    state = new_state(
        workflow_id="wf_test",
        tenant_id=1,
        shop_id=1,
        user_query="分析本月（2026-11-01 至 2026-11-30）GMV 趋势",
    )
    result = await make_nodes(runtime)["intent_parse"](state)
    assert result["intent"]["time_range"] == {"start": "2026-11-01", "end": "2026-11-30"}
