"""Offline multi-agent demo: run the real supervisor graph without any LLM API key.

Uses the project's deterministic FakeProvider to stand in for the LLM while the
graph itself (planner -> DAG validation -> parallel Send fan-out -> Tool Gateway
-> evaluation -> synthesis) and the tool handlers (real PostgreSQL queries) run
for real.

Run:  python -m scripts.demo_multiagent
      python -m scripts.demo_multiagent --tenant 1 --shop 1
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

from backend.core.db import dispose_engine, get_session_factory
from backend.orchestration.state import new_state
from backend.orchestration.supervisor import GraphRuntime, build_supervisor_graph
from backend.services.model_router.providers.base import ChatResult, Message, ToolCall, Usage
from backend.tools.catalog import get_tool_registry
from backend.tools.gateway import ToolGateway

INTENT = {
    "task_type": "sales_analysis",
    "entities": {"shop": "demo"},
    "time_range": {"start": "2026-11-01", "end": "2026-11-30"},
    "confidence": 0.9,
}

PLAN = {
    "reasoning": "GMV trend needs shop metrics; inventory risk needs operations data.",
    "tasks": [
        {
            "task_key": "shop_metrics",
            "agent": "analytics",
            "description": "Analyze GMV, orders and units for November 2026.",
            "dependencies": [],
            "critical": True,
        },
        {
            "task_key": "ops_check",
            "agent": "operations",
            "description": "Check returns and inventory risk.",
            "dependencies": [],
            "critical": False,
        },
    ],
}


def _tool_reply(name: str, arguments: dict[str, Any]) -> ChatResult:
    return ChatResult(
        content="",
        tool_calls=[ToolCall(id=f"call_{name}", name=name, arguments=arguments)],
        usage=Usage(prompt_tokens=120, completion_tokens=20, total_tokens=140),
        provider="fake",
        model="fake-demo",
    )


def _final_reply(summary: str) -> ChatResult:
    payload = {
        "summary": summary,
        "findings": [
            {
                "claim": "数据来自本地 PostgreSQL",
                "evidence_refs": ["tool:query_metrics"],
                "source_type": "tool",
            }
        ],
        "metrics": {"gmv": 186171564.57},
        "recommendations": [
            {"action": "关注高 GMV 日期", "rationale": "峰值集中", "priority": "medium"}
        ],
        "confidence": "high",
    }
    return ChatResult(
        content=json.dumps(payload, ensure_ascii=False),
        usage=Usage(prompt_tokens=200, completion_tokens=80, total_tokens=280),
        provider="fake",
        model="fake-demo",
    )


class DemoRouter:
    """Duck-typed ModelRouter: replays intent/plan, then drives real tool calls."""

    def __init__(self) -> None:
        self.script: list[ChatResult] = [
            ChatResult(
                content=json.dumps(INTENT),
                usage=Usage(prompt_tokens=50, completion_tokens=10, total_tokens=60),
                provider="fake",
                model="fake-demo",
            ),
            ChatResult(
                content=json.dumps(PLAN),
                usage=Usage(prompt_tokens=80, completion_tokens=20, total_tokens=100),
                provider="fake",
                model="fake-demo",
            ),
        ]
        self.calls: list[Message] = []

    async def chat(self, alias: str, messages: list[Message], **kwargs: Any) -> ChatResult:
        self.calls.append(messages[-1])
        if self.script:
            return self.script.pop(0)
        # Agent turns: first turn asks for a tool, second returns the contract.
        tool_messages = [m for m in messages if m.role == "tool"]
        if not tool_messages:
            if "operations" in str(messages[0].content).lower():
                return _tool_reply("get_low_stock_products", {})
            return _tool_reply("query_metrics", {"start": "2026-11-01", "end": "2026-11-30"})
        data = json.loads(tool_messages[-1].content or "{}")
        rendered = json.dumps(data, ensure_ascii=False)[:300]
        print(f"      [tool result] {tool_messages[-1].name}: {rendered}")
        return _final_reply("GMV 与库存已完成分析（离线演示）")

    async def aclose(self) -> None:  # pragma: no cover
        return None


async def run(tenant_id: int, shop_id: int, query: str) -> dict[str, Any]:
    router = DemoRouter()
    gateway = ToolGateway(get_tool_registry())
    async with get_session_factory()() as session:
        runtime = GraphRuntime(
            router=router,
            gateway=gateway,
            session=session,
            judge_enabled=False,
            task_session_factory=get_session_factory(),
        )
        graph = build_supervisor_graph(runtime).compile()
        initial = new_state(
            workflow_id="wf_demo_offline",
            tenant_id=tenant_id,
            shop_id=shop_id,
            user_query=query,
            market="TH",
            currency="THB",
        )
        final: dict[str, Any] = dict(initial)
        steps: list[str] = []
        async for update in graph.astream(initial, stream_mode="updates"):
            for node, branch in update.items():
                steps.append(node)
                if not isinstance(branch, dict):
                    continue
                if node == "run_task":
                    for key, result in (branch.get("agent_results") or {}).items():
                        print(f"  [agent] {key}: {result.get('status')} - {result.get('summary')}")
                        for finding in result.get("findings") or []:
                            refs = finding.get("evidence_refs")
                            print(f"          - {finding.get('claim')} {refs}")
                if node == "evaluate":
                    evaluation = (branch.get("evaluation_results") or [{}])[0]
                    print(f"  [evaluate] completed={evaluation.get('task_completed')} "
                          f"accuracy={evaluation.get('data_accuracy')} "
                          f"replan={evaluation.get('should_replan')}")
                for key, value in branch.items():
                    if key == "agent_results":
                        final[key] = {**final.get(key, {}), **value}
                    elif key in {"completed_tasks", "failed_tasks", "errors", "evaluation_results"}:
                        final[key] = [*final.get(key, []), *value]
                    else:
                        final[key] = value
        print("\n执行节点顺序：", " -> ".join(steps))
        print("\n工具调用审计：")
        for record in gateway.audit_log:
            print(f"  - {record.agent}/{record.task_key} {record.tool_name}: {record.status} "
                  f"{record.latency_ms}ms")
        report = final.get("final_report") or {}
        print(f"\n最终报告状态：{report.get('status')}")
        for section in report.get("sections", []):
            key, agent = section.get("task_key"), section.get("agent")
            print(f"  - {key} [{agent}] {section.get('summary')}")
    await dispose_engine()
    return final


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline multi-agent demo")
    parser.add_argument("--tenant", type=int, default=1)
    parser.add_argument("--shop", type=int, default=1)
    parser.add_argument("--query", default="分析本月 GMV 趋势并检查库存风险")
    args = parser.parse_args()
    asyncio.run(run(args.tenant, args.shop, args.query))


if __name__ == "__main__":
    main()
