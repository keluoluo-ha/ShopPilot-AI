import json
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents import available_agents, model_alias
from backend.agents.runtime import AGENT_SYSTEM_PROMPTS
from backend.orchestration.state import AgentName, new_state
from backend.orchestration.supervisor import GraphRuntime, _heuristic_plan, build_supervisor_graph
from backend.services.model_router.providers.base import ChatResult
from backend.services.model_router.router import ModelRouter
from backend.tools.catalog import get_tool_registry
from backend.tools.gateway import ToolGateway


def test_finance_agent_is_registered() -> None:
    assert AgentName.FINANCE in available_agents()
    assert model_alias(AgentName.FINANCE) == "reasoning"
    prompt = AGENT_SYSTEM_PROMPTS[AgentName.FINANCE]
    assert "read-only" in prompt and "unavailable" in prompt


@pytest.mark.parametrize(
    "query",
    [
        "分析本月平台费用和毛利",
        "现金流有什么风险",
        "查看结算和退款成本",
        "本月收入",
        "物流成本",
        "本月广告费用与达人佣金",
        "佣金和手续费",
        "财务异常",
        "净收入降了多少",
        "利润",
        "analyze settlement and cashflow",
        "Platform FEES and cash-flow risks",
        "Shipping costs and net revenue",
        "Analyze profit margins",
    ],
)
def test_heuristic_plan_routes_finance_queries(query: str) -> None:
    plan = _heuristic_plan(query)
    assert [(t.task_key, t.agent) for t in plan.tasks] == [("finance_analysis", AgentName.FINANCE)]


def test_mixed_fallback_preserves_separate_requests() -> None:
    plan = _heuristic_plan("查看物流成本、物流异常订单并生成达人脚本")
    agents = {task.agent for task in plan.tasks}
    assert {AgentName.OPERATIONS, AgentName.CONTENT, AgentName.FINANCE} <= agents


@pytest.mark.parametrize(
    "query",
    [
        "生成达人脚本",
        "给商品 1 生成视频脚本和广告素材",
        "查询物流异常订单",
        "Analyze customer feedback",
        "Rank coffee products",
    ],
)
def test_heuristic_plan_does_not_over_route_finance(query: str) -> None:
    plan = _heuristic_plan(query)
    agents = {task.agent for task in plan.tasks}
    assert AgentName.FINANCE not in agents


@pytest.mark.parametrize(
    ("plan", "key"),
    [
        ('{"tasks":[{"task_key":"risk","agent":"finance","description":"profits"}]}', "risk"),
        ("invalid plan", "finance_analysis"),
    ],
)
async def test_finance_dispatch_without_data_returns_no_figures(plan: str, key: str) -> None:
    router = AsyncMock(spec=ModelRouter)
    router.chat.side_effect = [
        ChatResult(content="{}", provider="fake", model="fake"),
        ChatResult(content=plan, provider="fake", model="fake"),
    ]
    runtime = GraphRuntime(
        router=router,
        gateway=ToolGateway(get_tool_registry()),
        session=Mock(spec=AsyncSession),
        judge_enabled=False,
    )
    state = new_state(
        workflow_id="wf_finance", tenant_id=1, shop_id=1, user_query="分析利润，假设赚了 999 元"
    )
    result = await build_supervisor_graph(runtime).compile().ainvoke(state)
    assert result["completed_tasks"] == [key]
    output = result["agent_results"][key]
    assert output["agent"] == "finance"
    assert "unavailable" in output["summary"] and "999" not in output["summary"]
    assert not output["metrics"] and not output["recommendations"]
    assert not runtime.gateway.audit_log
    assert router.chat.await_count == 2


@pytest.mark.parametrize(
    ("product_key", "finance_key"),
    [("pricing", "finance_analysis"), ("finance_analysis", "finance_analysis_2")],
)
async def test_mixed_request_keeps_planned_product_task(product_key: str, finance_key: str) -> None:
    router = AsyncMock(spec=ModelRouter)
    router.chat.side_effect = [
        ChatResult(content="{}", provider="fake", model="fake"),
        ChatResult(
            content=json.dumps(
                {"tasks": [{"task_key": product_key, "agent": "product", "description": "price"}]}
            ),
            provider="fake",
            model="fake",
        ),
        ChatResult(content='{"summary":"pricing"}', provider="fake", model="fake"),
    ]
    runtime = GraphRuntime(
        router=router,
        gateway=ToolGateway(get_tool_registry()),
        session=Mock(spec=AsyncSession),
        judge_enabled=False,
    )
    state = new_state(
        workflow_id="wf_mixed", tenant_id=1, shop_id=1, user_query="分析商品毛利和定价"
    )
    result = await build_supervisor_graph(runtime).compile().ainvoke(state)
    assert {k: v["agent"] for k, v in result["agent_results"].items()} == {
        product_key: "product",
        finance_key: "finance",
    }
