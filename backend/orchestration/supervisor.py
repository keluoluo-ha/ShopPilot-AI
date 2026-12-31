"""Supervisor graph: intent -> plan -> validate -> dispatch -> collect -> evaluate.

Parallelism uses LangGraph `Send`: the dispatch node fans out every ready task
to `run_task`, and the merge happens through the state reducers (a dict merge
for `agent_results`, list appends for everything else), so concurrent writes
never overwrite each other.

Failure policy:
- task failure -> recorded in `failed_tasks`, critical failures trigger replan
- evaluation failure -> replan while `replan_count < max_replans`
- replans exhausted -> final report is synthesized from partial results with
  the failure reasons included (never silently dropped)

Dependencies (router, gateway, session, runner factory) are injected through
`GraphRuntime` so the graph is testable with fakes.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import structlog
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.agents.supervisor.planner import PLANNER_PROMPT, PlannedTask, PlanSchema, parse_plan
from backend.orchestration.dag import ready_tasks, validate_dag
from backend.orchestration.evaluator import evaluate_rules, evaluate_with_judge
from backend.orchestration.state import (
    AgentInput,
    AgentName,
    AgentResultRef,
    Intent,
    SellerOSState,
    TaskNode,
    TaskStatus,
    TimeRange,
)
from backend.services.model_router.providers.base import Message
from backend.services.skills import catalog, resource_paths, select_skills
from backend.services.model_router.router import ModelRouter
from backend.tools.gateway import ToolGateway
from backend.tools.registry import ToolContext
from database.models.identity import Shop

logger = structlog.get_logger(__name__)

MAX_REPLANS = 2
MAX_CONCURRENT_TASKS = 4

_FINANCE_TERMS = re.compile(
    r"财务异常|财务|结算|手续费|达人佣金|佣金|广告费|费用|退款成本|物流成本|物流费|毛利|利润|"
    r"现金流|回款|平台费|收入|营收"
    r"|\b(?:finance|financial|settlements?|fees?|commissions?|revenue|income|"
    r"cash[\s-]?flows?|(?:refund|shipping|logistics)[\s-]+costs?|margins?|profits?)\b",
    re.IGNORECASE | re.ASCII,
)

# ----------------------------------------------------------------------- runtime
EventSink = Callable[[str, dict[str, Any]], Awaitable[None]]
RunnerFactory = Callable[[AgentName, ToolContext], Any]


@dataclass
class GraphRuntime:
    router: ModelRouter
    gateway: ToolGateway
    session: AsyncSession
    runner_factory: RunnerFactory | None = None
    event_sink: EventSink | None = None
    max_replans: int = MAX_REPLANS
    judge_enabled: bool = True
    task_session_factory: Callable[[], Any] | None = None
    extras: dict[str, Any] = field(default_factory=dict)
    _emit_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def emit(self, event: str, data: dict[str, Any]) -> None:
        if self.event_sink is None:
            return
        # Parallel branches share one event sink; serialize writes because a
        # single AsyncSession cannot be used concurrently.
        async with self._emit_lock:
            await self.event_sink(event, data)

    @asynccontextmanager
    async def task_session(self) -> AsyncIterator[AsyncSession]:
        """A session per parallel task: concurrent branches must not share one."""
        if self.task_session_factory is None:
            yield self.session
            return
        async with self.task_session_factory() as session:
            yield session


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _tasks(state: SellerOSState) -> dict[str, TaskNode]:
    return {t["task_key"]: TaskNode.model_validate(t) for t in state.get("task_dag", [])}


def _sync_dag(state: SellerOSState, tasks: dict[str, TaskNode]) -> list[dict[str, Any]]:
    return [t.model_dump(mode="json") for t in tasks.values()]


# ------------------------------------------------------------------------ nodes
def make_nodes(
    runtime: GraphRuntime,
) -> dict[str, Callable[..., Awaitable[dict[str, Any]]] | Callable[..., list[Send] | str]]:
    # The agent registry itself imports orchestration state during initialization.
    from backend.agents import available_agents, build_agent_runner
    from backend.agents.finance import RELATIVE_PERIOD, finance_period

    async def intent_parse(state: SellerOSState) -> dict[str, Any]:
        query = state.get("user_query", "")
        prompt = (
            "Classify this commerce analytics request. Return ONLY JSON: "
            '{"task_type": str, "entities": {shop|product|category: str}, '
            '"time_range": {"start": "YYYY-MM-DD"|null, "end": "YYYY-MM-DD"|null}, '
            '"confidence": 0-1}\n\nRequest: ' + query
        )
        intent = Intent(task_type="general_analysis", confidence=0.3)
        try:
            reply = await runtime.router.chat(
                "supervisor", [Message(role="user", content=prompt)], agent_name="supervisor"
            )
            start, end = reply.content.find("{"), reply.content.rfind("}")
            if start != -1:
                intent = Intent.model_validate(json.loads(reply.content[start : end + 1]))
        except Exception:  # noqa: BLE001 - heuristic fallback keeps the workflow alive
            intent = Intent(task_type="general_analysis", confidence=0.3)
        if _FINANCE_TERMS.search(query) or intent.task_type == "finance_analysis":
            if intent.task_type == "general_analysis":
                intent.task_type = "finance_analysis"
            today = None
            if RELATIVE_PERIOD.search(query) and runtime.session is not None:
                zone = await runtime.session.scalar(
                    select(Shop.timezone).where(
                        Shop.tenant_id == state["tenant_id"], Shop.id == state["shop_id"]
                    )
                )
                if isinstance(zone, str):
                    try:
                        today = datetime.now(ZoneInfo(zone)).date()
                    except (ValueError, ZoneInfoNotFoundError):
                        logger.warning("finance_timezone_unavailable", shop=state["shop_id"])
            intent.time_range = finance_period(query, intent.time_range, today)
        elif RELATIVE_PERIOD.search(query) and runtime.session is not None:
            today = None
            zone = None
            try:
                zone = await runtime.session.scalar(
                    select(Shop.timezone).where(
                        Shop.tenant_id == state["tenant_id"], Shop.id == state["shop_id"]
                    )
                )
            except Exception:  # noqa: BLE001 - shop lookup must not break offline intent parsing
                logger.warning("finance_shop_lookup_unavailable", shop=state["shop_id"])
            if isinstance(zone, str):
                try:
                    today = datetime.now(ZoneInfo(zone)).date()
                except (ValueError, ZoneInfoNotFoundError):
                    logger.warning("finance_timezone_unavailable", shop=state["shop_id"])
            intent.time_range = finance_period(query, intent.time_range, today)
        await runtime.emit("intent_parsed", intent.model_dump(mode="json"))
        logger.info(
            "flow_intent",
            workflow_id=state["workflow_id"],
            task_type=intent.task_type,
            confidence=intent.confidence,
            entities=intent.entities,
            time_range=intent.time_range.model_dump(mode="json"),
        )
        return {"intent": intent.model_dump(mode="json"), "updated_at": _now()}

    async def plan(state: SellerOSState) -> dict[str, Any]:
        query = state.get("user_query", "")
        intent = state.get("intent", {})
        feedback = ""
        evaluations = state.get("evaluation_results") or []
        if evaluations:
            feedback = f"\nPrevious evaluation feedback: {evaluations[-1].get('feedback', '')}"
        prompt = (
            f"{PLANNER_PROMPT}\n\n用简体中文填写 reasoning 和 description。\n\nUser request: {query}\n"
            f"Intent: {json.dumps(intent, ensure_ascii=False)}{feedback}\n"
            "Available SOPs (use their domain agents for procedural tasks): "
            + ", ".join(f"{s.name}: {s.description}" for s in catalog().values())
        )
        parsed: PlanSchema | None = None
        content_keywords = (
            "脚本",
            "分镜",
            "视频",
            "storyboard",
            "viral",
            "爆款",
            "达人",
            "influencer",
            "广告",
            "素材",
        )
        if not any(word in query.lower() for word in content_keywords):
            try:
                reply = await runtime.router.chat(
                    "supervisor", [Message(role="user", content=prompt)], agent_name="supervisor"
                )
                parsed = parse_plan(reply.content)
            except Exception:  # noqa: BLE001 - fall back to the heuristic plan
                parsed = None
        parsed = _resolve_plan(query, parsed)
        tasks = parsed.to_task_nodes()
        for task in tasks:
            task.skill = next((s.name for s in select_skills(query)
                               if task.agent.value in s.agents), None)
        plan_data = parsed.model_dump(mode="json")
        for item, task in zip(plan_data["tasks"], tasks, strict=True):
            item["skill"] = task.skill
        await runtime.emit(
            "plan_created",
            {"reasoning": parsed.reasoning, "tasks": [t.model_dump(mode="json") for t in tasks]},
        )
        logger.info(
            "flow_plan",
            workflow_id=state["workflow_id"],
            reasoning=parsed.reasoning,
            tasks=[{"task_key": t.task_key, "agent": t.agent.value, "skill": t.skill, "description": t.description} for t in tasks],
            skills=sorted({t.skill for t in tasks if t.skill}),
        )
        return {
            "execution_plan": plan_data,
            "task_dag": [t.model_dump(mode="json") for t in tasks],
            "requires_replanning": False,
            "updated_at": _now(),
        }

    async def validate_plan(state: SellerOSState) -> dict[str, Any]:
        tasks = _tasks(state)
        validation = validate_dag(list(tasks.values()), available_agents=available_agents())
        if validation.valid:
            logger.info("flow_plan_validated", workflow_id=state["workflow_id"], tasks=sorted(tasks))
            return {}
        logger.warning("flow_plan_invalid", workflow_id=state["workflow_id"], errors=validation.errors)
        await runtime.emit("plan_invalid", {"errors": validation.errors})
        return {
            "errors": [{"stage": "validate_plan", "message": e} for e in validation.errors],
            "requires_replanning": True,
            "replan_count": state.get("replan_count", 0) + 1,
        }

    def fan_out(state: SellerOSState) -> list[Send] | str:
        """Fan out every ready task with Send; aggregate when the DAG is stalled."""
        tasks = _tasks(state)
        completed = set(state.get("completed_tasks", []))
        active = set(state.get("active_tasks", []))
        ready = ready_tasks(tasks, completed=completed, active=active)[:MAX_CONCURRENT_TASKS]
        if not ready:
            return "aggregate"
        return [
            Send(
                "run_task",
                {
                    "workflow_id": state["workflow_id"],
                    "task": tasks[key].model_dump(mode="json"),
                    "state": _minimal(state),
                },
            )
            for key in ready
        ]

    async def run_task(payload: dict[str, Any]) -> dict[str, Any]:
        task = TaskNode.model_validate(payload["task"])
        state = payload["state"]
        async with runtime.task_session() as session:
            context = ToolContext(
                session=session,
                tenant_id=int(state["tenant_id"]),
                shop_id=int(state["shop_id"]),
                workflow_id=state["workflow_id"],
                task_key=task.task_key,
                agent=task.agent,
                router=runtime.router,
                market=state.get("market", ""),
                currency=state.get("currency", ""),
            )
            factory = runtime.runner_factory or (
                lambda agent, ctx: build_agent_runner(
                    agent, router=runtime.router, gateway=runtime.gateway, tool_context=ctx
                )
            )
            upstream = [
                AgentResultRef.model_validate(ref)
                for key, ref in (state.get("agent_results") or {}).items()
                if key in task.dependencies
            ]
            agent_input = AgentInput(
                workflow_id=state["workflow_id"],
                tenant_id=int(state["tenant_id"]),
                shop_id=int(state["shop_id"]),
                market=state.get("market", ""),
                currency=state.get("currency", ""),
                task_key=task.task_key,
                description=task.description,
                user_query=state.get("user_query", ""),
                time_range=TimeRange(
                    start=(state.get("intent") or {}).get("time_range", {}).get("start"),
                    end=(state.get("intent") or {}).get("time_range", {}).get("end"),
                ),
                upstream_results=upstream,
                skill=task.skill,
            )
            logger.info(
                "flow_task_started",
                workflow_id=state["workflow_id"],
                task=task.task_key,
                agent=task.agent.value,
                skill=task.skill,
                description=task.description,
            )
            await runtime.emit(
                "task_started",
                {
                    "task_key": task.task_key,
                    "agent": task.agent.value,
                    "skill": agent_input.skill,
                },
            )
            try:
                if task.skill:
                    selected = [s for s in select_skills(agent_input.user_query)
                                if task.agent.value in s.agents]
                    agent_input.auxiliary_skills = [s.name for s in selected if s.name != task.skill]
                    logger.info(
                        "flow_skills_selected",
                        workflow_id=state["workflow_id"],
                        task=task.task_key,
                        agent=task.agent.value,
                        primary_skill=task.skill,
                        auxiliary_skills=agent_input.auxiliary_skills,
                        all_skills=[s.name for s in selected],
                    )
                    for skill in selected:
                        resources = resource_paths(skill.name, agent_input.user_query)
                        await runtime.emit("skill_loaded", {
                            "task_key": task.task_key, "skill": skill.name,
                            "resources": resources,
                        })
                        logger.info(
                            "flow_skill_loaded",
                            workflow_id=state["workflow_id"],
                            task=task.task_key,
                            agent=task.agent.value,
                            skill=skill.name,
                            resources=resources,
                        )
                logger.info(
                    "flow_agent_running",
                    workflow_id=state["workflow_id"],
                    task=task.task_key,
                    agent=task.agent.value,
                    skill=task.skill,
                    auxiliary_skills=agent_input.auxiliary_skills,
                )
                runner = factory(task.agent, context)
                output = await runner.run(agent_input)
                status = output.status
                summary, error = output.summary, output.error
                artifact = {
                    "findings": [f.model_dump(mode="json") for f in output.findings],
                    "metrics": {k: str(v) for k, v in output.metrics.items()},
                    "recommendations": [r.model_dump(mode="json") for r in output.recommendations],
                    "confidence": output.confidence,
                }
                if output.finance is not None:
                    artifact["finance"] = output.finance.model_dump(mode="json")
                if task.skill:
                    artifact["skills"] = [task.skill, *agent_input.auxiliary_skills]
            except Exception as exc:  # noqa: BLE001 - a task never crashes the workflow
                logger.warning("task_failed", workflow_id=state["workflow_id"], task=task.task_key, error=str(exc))
                status, summary, error, artifact = "failed", "", f"{type(exc).__name__}: {exc}", {}

            logger.info(
                "flow_agent_finished",
                workflow_id=state["workflow_id"],
                task=task.task_key,
                agent=task.agent.value,
                status=status,
                summary=summary[:800],
                findings=[f.get("claim", "")[:200] for f in artifact.get("findings", [])],
                recommendations=[r.get("action", "")[:200] for r in artifact.get("recommendations", [])],
                skills=artifact.get("skills"),
                error=error,
            )
            run_id = str(uuid.uuid4())
            ref = AgentResultRef(
                agent=task.agent,
                task_key=task.task_key,
                run_id=run_id,
                status=status if status in {"completed", "failed", "skipped"} else "failed",
                summary=summary[:1000],
                confidence=artifact.get("confidence", "medium") if artifact else "low",
            )
        await runtime.emit(
            "task_finished",
            {
                "task_key": task.task_key,
                "agent": task.agent.value,
                "status": ref.status,
                "summary": ref.summary,
            },
        )
        return {
            "agent_results": {task.task_key: {**ref.model_dump(mode="json"), **artifact}},
            "completed_tasks": [task.task_key] if ref.status == "completed" else [],
            "failed_tasks": [task.task_key] if ref.status != "completed" else [],
            "active_tasks": [],
            "errors": [{"stage": "run_task", "task": task.task_key, "message": error}]
            if error
            else [],
        }

    async def collect(state: SellerOSState) -> dict[str, Any]:
        tasks = _tasks(state)
        completed = set(state.get("completed_tasks", []))
        failed = set(state.get("failed_tasks", []))
        for key in completed:
            if key in tasks:
                tasks[key].status = TaskStatus.COMPLETED
        for key in failed:
            if key in tasks:
                tasks[key].status = TaskStatus.FAILED
        return {"task_dag": _sync_dag(state, tasks), "updated_at": _now()}

    async def aggregate(state: SellerOSState) -> dict[str, Any]:
        results = state.get("agent_results") or {}
        await runtime.emit("aggregated", {"results": sorted(results)})
        return {"updated_at": _now()}

    async def evaluate(state: SellerOSState) -> dict[str, Any]:
        tasks = _tasks(state)
        results = state.get("agent_results") or {}
        rules = evaluate_rules(
            results=results,
            task_agent={k: t.agent.value for k, t in tasks.items()},
            critical_tasks={t.task_key for t in tasks.values() if t.critical},
            currency=state.get("currency", ""),
        )
        final = rules
        # Missing platform records cannot be recovered by model-driven replanning.
        finance_only = bool(tasks) and all(t.agent == AgentName.FINANCE for t in tasks.values())
        if runtime.judge_enabled and rules.task_completed and not finance_only:
            final = await evaluate_with_judge(
                router=runtime.router,
                query=state.get("user_query", ""),
                rules=rules,
                results=results,
            )
        replan = final.should_replan and state.get("replan_count", 0) < runtime.max_replans
        await runtime.emit("evaluated", {**final.model_dump(mode="json"), "will_replan": replan})
        logger.info(
            "flow_evaluated",
            workflow_id=state["workflow_id"],
            task_completed=final.task_completed,
            data_accuracy=final.data_accuracy,
            evidence_score=final.evidence_score,
            business_logic_valid=final.business_logic_valid,
            should_replan=final.should_replan,
            will_replan=replan,
            issues=final.issues,
            feedback=final.feedback,
        )
        return {
            "evaluation_results": [final.model_dump(mode="json")],
            "evaluation_passed": final.task_completed and not final.should_replan,
            "requires_replanning": replan,
            "replan_count": state.get("replan_count", 0) + (1 if replan else 0),
            "updated_at": _now(),
        }

    async def synthesize(state: SellerOSState) -> dict[str, Any]:
        results = state.get("agent_results") or {}
        evaluations = state.get("evaluation_results") or []
        passed = state.get("evaluation_passed", False)
        sections = [
            {
                "task_key": key,
                "agent": value.get("agent"),
                "summary": value.get("summary", ""),
                "findings": value.get("findings", []),
                "metrics": value.get("metrics", {}),
                "recommendations": value.get("recommendations", []),
                **({"skills": value["skills"]} if "skills" in value else {}),
                "confidence": value.get("confidence", "medium"),
                **value.get("finance", {}),
            }
            for key, value in sorted(results.items())
        ]
        report = {
            "workflow_id": state.get("workflow_id"),
            "query": state.get("user_query"),
            "generated_at": _now(),
            "status": "completed" if passed else "partial",
            "sections": sections,
            "evaluation": evaluations[-1] if evaluations else None,
            "failed_tasks": sorted(state.get("failed_tasks", [])),
            "errors": state.get("errors", [])[-5:],
        }
        await runtime.emit("report_ready", {"status": report["status"]})
        logger.info(
            "flow_report_ready",
            workflow_id=state["workflow_id"],
            status=report["status"],
            sections=[{"task_key": s["task_key"], "agent": s["agent"]} for s in sections],
            failed_tasks=report["failed_tasks"],
        )
        return {"final_report": report, "updated_at": _now()}

    return {
        "intent_parse": intent_parse,
        "plan": plan,
        "validate_plan": validate_plan,
        "fan_out": fan_out,
        "run_task": run_task,
        "collect": collect,
        "aggregate": aggregate,
        "evaluate": evaluate,
        "synthesize": synthesize,
    }


def _minimal(state: SellerOSState) -> dict[str, Any]:
    """Only what a task needs - Send payloads are copied into every branch."""
    return {
        "workflow_id": state["workflow_id"],
        "user_query": state.get("user_query", ""),
        "tenant_id": state["tenant_id"],
        "shop_id": state["shop_id"],
        "market": state.get("market", ""),
        "currency": state.get("currency", ""),
        "intent": state.get("intent", {}),
        "agent_results": state.get("agent_results", {}),
    }


def _finance_task(query: str, key: str = "finance_analysis") -> PlannedTask:
    return PlannedTask(
        task_key=key,
        agent=AgentName.FINANCE,
        description=f"Analyze financial metrics read-only: {query[:1500]}",
    )


def _supplement_task(
    plan: PlanSchema, query: str, base_key: str, make: Callable[[str, str], PlannedTask]
) -> PlanSchema:
    keys = {t.task_key for t in plan.tasks}
    key = base_key
    suffix = 2
    while key in keys:
        key = f"{base_key}_{suffix}"
        suffix += 1
    plan.tasks.append(make(query, key))
    return plan


def _resolve_plan(query: str, plan: PlanSchema | None) -> PlanSchema:
    """Preserve planned tasks, supplementing finance tasks if omitted."""
    if plan is None:
        return _heuristic_plan(query)
    if _FINANCE_TERMS.search(query):
        if not any(t.agent == AgentName.FINANCE for t in plan.tasks):
            plan = _supplement_task(plan, query, "finance_analysis", _finance_task)
    return plan


def _heuristic_plan(query: str) -> PlanSchema:
    """Keyword fallback so a planner outage degrades instead of failing."""
    # Match entire phrases first: shipping costs do not request a shipping check.
    lowered, finance_matches = _FINANCE_TERMS.subn(" ", query.lower())
    tasks: list[PlannedTask] = []

    def add(key: str, agent: str, description: str) -> None:
        tasks.append(PlannedTask(task_key=key, agent=AgentName(agent), description=description))

    if any(w in lowered for w in ("gmv", "销售", "订单", "trend", "趋势", "anomaly", "异常")):
        add("shop_metrics", "analytics", "Analyze shop GMV, orders and anomalies.")
    if any(w in lowered for w in ("product", "商品", "sku", "库存", "stock")):
        add("product_analysis", "product", "Rank products and check stock risk.")
    if any(
        w in lowered for w in ("market", "市场", "competitor", "竞品", "trend", "趋势", "category")
    ):
        add("market_research", "research", "Research category and market context.")
    if any(
        w in lowered
        for w in ("order", "订单", "return", "退货", "inventory", "库存", "shipping", "物流")
    ):
        add("operations_check", "operations", "Check orders, returns and inventory issues.")
    if any(
        w in lowered
        for w in (
            "script",
            "脚本",
            "视频",
            "video",
            "storyboard",
            "分镜",
            "viral",
            "爆款",
            "content",
            "内容",
        )
    ):
        instruction = (
            "Use analyze_viral_pattern to break down the example structure. Label it as mock."
            if any(w in lowered for w in ("拆解", "视频结构", "viral pattern"))
            else "Create a mock script and storyboard respecting the requested duration."
        )
        add("content_script", "content", f"{instruction} Request: {query[:1500]}")
    if any(w in lowered for w in ("达人", "influencer", "creator", "合作")):
        add("influencer_angles", "influencer", f"Suggest creator types and angles: {query[:1500]}")
    if any(w in lowered for w in ("广告", "ads", "ad creative", "素材", "标题")):
        add("ad_creative", "ads", f"Generate mock ad creative, hooks and risks: {query[:1500]}")
    elif finance_matches:
        tasks.append(_finance_task(query))
    if not tasks:
        add("shop_metrics", "analytics", "General shop performance overview.")
    return PlanSchema(reasoning="heuristic fallback", tasks=tasks)


# ------------------------------------------------------------------------ graph
def _after_validate(state: SellerOSState) -> str:
    if state.get("requires_replanning") and state.get("replan_count", 0) <= MAX_REPLANS:
        return "plan"
    return "dispatch"


def _after_collect(state: SellerOSState) -> str:
    tasks = _tasks(state)
    completed = set(state.get("completed_tasks", [])) | set(state.get("failed_tasks", []))
    if ready_tasks(tasks, completed=completed):
        return "dispatch"
    return "aggregate"


def _after_evaluate(state: SellerOSState) -> str:
    if state.get("requires_replanning"):
        return "plan"
    return "synthesize"


def build_supervisor_graph(runtime: GraphRuntime) -> Any:
    nodes = make_nodes(runtime)
    graph: StateGraph[SellerOSState] = StateGraph(SellerOSState)

    for name, fn in nodes.items():
        graph.add_node(name, fn)  # type: ignore[arg-type, unused-ignore]

    graph.add_edge(START, "intent_parse")
    graph.add_edge("intent_parse", "plan")
    graph.add_edge("plan", "validate_plan")
    graph.add_conditional_edges(
        "validate_plan",
        _after_validate,
        {"plan": "plan", "dispatch": "collect"},
    )
    # fan_out returns Send objects for every ready task, or "aggregate".
    graph.add_conditional_edges("collect", nodes["fan_out"], ["run_task", "aggregate"])  # type: ignore[arg-type]
    graph.add_edge("run_task", "collect")
    graph.add_edge("aggregate", "evaluate")
    graph.add_conditional_edges(
        "evaluate", _after_evaluate, {"plan": "plan", "synthesize": "synthesize"}
    )
    graph.add_edge("synthesize", END)
    return graph
