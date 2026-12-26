"""Recorded benchmark cases for Phase 1 evaluation.

Every case supplies a deterministic LLM trace (intent, plan, optional judge)
and the expected supervisor-graph outcome. The harness runs the real graph and
checks routing, planning, tool calls, task completion, metrics, report sections,
evidence and failure behavior. Ground truth values come from the seeded demo
shop (tenant 1): TH=shop 1, VN=shop 2, dates 2026-11-01..2026-11-30.
"""

from __future__ import annotations

from typing import Any

from backend.evaluation.models import (
    BenchmarkCase,
    CaseCategory,
    ContentQualityExpectation,
    ExpectedOutcome,
    ExpectedToolCall,
    FinanceExpectation,
    JudgeVerdict,
    KnowledgeExpectation,
)
from backend.orchestration.state import AgentName


# --------------------------------------------------------------------- helpers
def _intent(
    task_type: str, *, start: str | None = "2026-11-01", end: str | None = "2026-11-30"
) -> dict[str, Any]:
    return {
        "task_type": task_type,
        "entities": {},
        "time_range": {"start": start, "end": end},
        "confidence": 0.95,
    }


def _plan(*tasks: tuple[str, str]) -> dict[str, Any]:
    return {
        "reasoning": "benchmark recorded plan",
        "tasks": [
            {
                "task_key": key,
                "agent": agent,
                "description": (
                    "Search the handbook via search_knowledge for the benchmark query"
                    if key == "handbook_lookup"
                    else f"{key} for the benchmark query"
                ),
                "dependencies": [],
                "critical": key == tasks[0][0],
            }
            for key, agent in tasks
        ],
    }


def _chain(*tasks: tuple[str, str]) -> dict[str, Any]:
    return {
        "reasoning": "benchmark recorded chain",
        "tasks": [
            {
                "task_key": key,
                "agent": agent,
                "description": f"{key} dependency chain",
                "dependencies": [tasks[i - 1][0]] if i else [],
                "critical": i == 0,
            }
            for i, (key, agent) in enumerate(tasks)
        ],
    }


def _out(
    summary: str,
    *,
    metrics: dict[str, str] | None = None,
    claim: str = "数据来自工具查询结果",
    evidence: str = "tool:benchmark",
    confidence: str = "high",
) -> dict[str, Any]:
    return {
        "output": {
            "summary": summary,
            "findings": [{"claim": claim, "evidence_refs": [evidence], "source_type": "tool"}],
            "metrics": metrics or {},
            "recommendations": [
                {"action": "复核异常并持续监控", "rationale": summary, "priority": "medium"}
            ],
            "confidence": confidence,
        },
        "tool_calls": [],
    }


def _out_with_tool(
    summary: str,
    tool: str,
    arguments: dict[str, Any],
    *,
    metrics: dict[str, str] | None = None,
    claim: str = "数据来自工具查询结果",
    evidence: str = "tool:benchmark",
    confidence: str = "high",
) -> dict[str, Any]:
    data = _out(summary, metrics=metrics, claim=claim, evidence=evidence, confidence=confidence)
    data["tool_calls"] = [{"tool": tool, "arguments": arguments}]
    return data


def _case(
    number: int,
    name: str,
    category: CaseCategory,
    query: str,
    intent: dict[str, Any],
    plan: dict[str, Any],
    expected: ExpectedOutcome,
    outputs: dict[str, dict[str, Any]] | None = None,
    *,
    shop_id: int = 1,
    currency: str = "THB",
    market: str = "TH",
    judge: JudgeVerdict | None = None,
) -> BenchmarkCase:
    return BenchmarkCase(
        id=f"bm-{number:03d}",
        name=name,
        category=category,
        query=query,
        shop_id=shop_id,
        currency=currency,
        market=market,
        intent=intent,
        plan=plan,
        agent_outputs=outputs or {"task": _out("任务完成")},
        expected=expected,
        judge=judge or JudgeVerdict(),
    )


# --------------------------------------------------------------- 1-12 intent
_INTENT_QUERIES = [
    ("本月 GMV 趋势如何", "sales_analysis", "shop_metrics", "analytics"),
    ("分析最近 30 天订单和营收", "revenue_analysis", "shop_metrics", "analytics"),
    ("哪个 SKU 卖得最好", "product_ranking", "product_rank", "product"),
    ("库存有什么风险", "inventory_risk", "inventory_risk", "operations"),
    ("退货和退款情况怎么样", "returns_analysis", "returns_check", "operations"),
    ("帮我看看市场趋势", "market_research", "market_research", "research"),
    ("竞品数据能分析吗", "competitor_analysis", "competitor_check", "research"),
    ("分析商品毛利和定价", "profit_analysis", "margin_review", "product"),
    ("今天店铺整体表现", "daily_overview", "daily_metrics", "analytics"),
    ("查询物流异常订单", "shipping_status", "shipping_check", "operations"),
    ("做一份经营决策报告", "decision_report", "decision_context", "analytics"),
    ("分析 11 月的异常销售日", "anomaly_detection", "anomaly_check", "analytics"),
]
CASES: list[BenchmarkCase] = []
for i, (query, task_type, key, agent) in enumerate(_INTENT_QUERIES, 1):
    outputs = {
        key: _out_with_tool(
            "任务完成，结论有证据支撑",
            "query_metrics" if agent == "analytics" else "get_products",
            {"start": "2026-11-01", "end": "2026-11-30"},
        )
    }
    if agent == "analytics":
        routed_tool, routed_args = "query_metrics", {"start": "2026-11-01", "end": "2026-11-30"}
    elif agent == "product":
        routed_tool, routed_args = "get_products", {}
    elif agent == "research":
        routed_tool, routed_args = "search_web", {"query": query}
    else:
        routed_tool, routed_args = "get_orders", {}
    outputs = {key: _out_with_tool("任务完成，结论有证据支撑", routed_tool, routed_args)}
    outputs[key]["output"]["status"] = "completed"
    outputs[key]["output"]["tool_calls"] = outputs[key]["tool_calls"]
    CASES.append(
        _case(
            i,
            f"意图识别：{query[:12]}",
            CaseCategory.INTENT,
            query,
            _intent(task_type),
            _plan((key, agent)),
            ExpectedOutcome(
                task_type=task_type,
                task_keys=[key],
                agents=[agent],
                completed=[key],
                status="completed",
                sections=[key],
                tool_calls=[ExpectedToolCall(tool=routed_tool, agent=agent)],
            ),
            outputs,
        )
    )

# ----------------------------------------------------------- 13-26 BI numeric
_BI_QUERIES: list[tuple[str, str, str, str, dict[str, Any]]] = [
    (
        "本月 GMV 是多少",
        "gmv",
        "320813.53",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
    (
        "本月有效订单数是多少",
        "paid_orders",
        "199",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
    (
        "本月卖出多少件商品",
        "units",
        "394",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
    (
        "本月退款金额",
        "refund",
        "12977.41",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
    (
        "11 月 15 日 GMV",
        "gmv",
        "12874.67",
        "query_metrics",
        {"start": "2026-11-15", "end": "2026-11-15"},
    ),
    (
        "11 月 15 日有效订单",
        "paid_orders",
        "9",
        "query_metrics",
        {"start": "2026-11-15", "end": "2026-11-15"},
    ),
    (
        "11 月 15 日销量",
        "units",
        "15",
        "query_metrics",
        {"start": "2026-11-15", "end": "2026-11-15"},
    ),
    (
        "越南店本月 GMV",
        "gmv",
        "183385556.40",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
    (
        "越南店本月订单",
        "paid_orders",
        "208",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
    (
        "越南店 11 月 15 日 GMV",
        "gmv",
        "1925916.99",
        "query_metrics",
        {"start": "2026-11-15", "end": "2026-11-15"},
    ),
    (
        "GMV 变化由订单还是客单价驱动",
        "order_effect",
        "-0.10",
        "decompose_gmv_change",
        {
            "start": "2026-11-16",
            "end": "2026-11-30",
            "compare_start": "2026-11-01",
            "compare_end": "2026-11-15",
        },
    ),
    ("帮我检查异常销售日", "anomaly_count", "0", "detect_anomalies", {"z_threshold": 2}),
    (
        "净收入数据是多少",
        "net_revenue",
        "307836.12",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
    (
        "查询取消订单数量",
        "cancelled_orders",
        "25",
        "query_metrics",
        {"start": "2026-11-01", "end": "2026-11-30"},
    ),
]
for i, (query, metric, value, tool, args) in enumerate(_BI_QUERIES, 13):
    is_vn = i >= 21 and i <= 23
    is_day = i in (17, 18, 19, 23)
    start = "2026-11-15" if is_day else ("2026-11-16" if i == 24 else "2026-11-01")
    end = "2026-11-15" if is_day else ("2026-11-30" if i != 24 else "2026-11-15")
    intent = _intent("bi_query", start=start, end=end)
    if i == 24:
        intent["time_range"] = {"start": "2026-11-16", "end": "2026-11-30"}
    key = "bi_metrics"
    outputs = {"bi_metrics": _out_with_tool("数值来自指标表", tool, args, metrics={metric: value})}
    expected = ExpectedOutcome(
        task_type="bi_query",
        task_keys=[key],
        agents=["analytics"],
        completed=[key],
        status="completed",
        sections=[key],
        metrics={metric: value},
        tool_calls=[ExpectedToolCall(tool=tool, agent="analytics", arguments=args)],
    )
    CASES.append(
        _case(
            i,
            f"BI 数值：{query[:12]}",
            CaseCategory.BI_NUMERIC,
            query,
            intent,
            _plan((key, "analytics")),
            expected,
            outputs,
            shop_id=2 if is_vn else 1,
            currency="VND" if is_vn else "THB",
            market="VN" if is_vn else "TH",
        )
    )

# ---------------------------------------------------- 27-38 product diagnosis
_PRODUCT_QUERIES: list[tuple[str, str, dict[str, Any]]] = [
    ("列出店铺商品", "get_products", {}),
    ("查看商品详情", "get_product_detail", {"product_id": 1}),
    ("按 GMV 排行商品", "compare_products", {"order": "gmv"}),
    ("按销量排行商品", "compare_products", {"order": "units"}),
    ("计算商品毛利", "calculate_profit_margin", {"product_id": 1, "unit_cost": 100}),
    ("查看 SKU 库存", "get_inventory", {}),
    ("低库存商品有哪些", "get_low_stock_products", {"threshold": 10}),
    ("品类销售趋势", "get_category_trends", {}),
    ("商品毛利诊断", "calculate_profit_margin", {"product_id": 2, "unit_cost": 150}),
    ("SKU 库存风险", "get_low_stock_products", {"threshold": 5}),
    ("商品与库存综合诊断", "compare_products", {"order": "gmv"}),
    ("分析商品客单价和销量", "compare_products", {"order": "units"}),
]
for i, (query, tool, args) in enumerate(_PRODUCT_QUERIES, 27):
    key = "product_check"
    agent = "research" if tool == "get_category_trends" else "product"
    if tool == "get_inventory" or tool == "get_low_stock_products":
        agent = "operations"
    outputs = {key: _out_with_tool("商品诊断完成", tool, args)}
    CASES.append(
        _case(
            i,
            f"商品诊断：{query[:12]}",
            CaseCategory.PRODUCT_DIAGNOSIS,
            query,
            _intent("product_diagnosis"),
            _plan((key, agent)),
            ExpectedOutcome(
                task_type="product_diagnosis",
                task_keys=[key],
                agents=[agent],
                completed=[key],
                status="completed",
                sections=[key],
                tool_calls=[ExpectedToolCall(tool=tool, agent=agent, arguments=args)],
            ),
            outputs,
        )
    )

# ------------------------------------------------------ 39-46 report sections
_REPORT_QUERIES = [
    ("生成经营日报", [("shop_metrics", "analytics"), ("ops_check", "operations")]),
    (
        "生成多维度决策报告",
        [("shop_metrics", "analytics"), ("product_rank", "product"), ("ops_check", "operations")],
    ),
    ("市场与店铺综合分析", [("shop_metrics", "analytics"), ("market_research", "research")]),
    ("销售与商品联动分析", [("shop_metrics", "analytics"), ("product_rank", "product")]),
    (
        "带依赖的三段报告",
        [("shop_metrics", "analytics"), ("product_rank", "product"), ("summary_task", "analytics")],
    ),
    (
        "完整店铺诊断报告",
        [
            ("shop_metrics", "analytics"),
            ("product_rank", "product"),
            ("ops_check", "operations"),
            ("market_research", "research"),
        ],
    ),
    ("日报加竞品检查", [("shop_metrics", "analytics"), ("competitor_check", "research")]),
    ("库存与退货专题报告", [("inventory_risk", "operations"), ("returns_check", "operations")]),
]
for i, (query, tasks) in enumerate(_REPORT_QUERIES, 39):
    plan = _chain(*tasks) if len(tasks) == 3 and query.startswith("带依赖") else _plan(*tasks)
    outputs = {
        key: _out(f"{key} 报告章节", claim="来自工具查询", evidence=f"tool:{key}")
        for key, _ in tasks
    }
    CASES.append(
        _case(
            i,
            f"报告章节：{query[:12]}",
            CaseCategory.REPORT_SECTION,
            query,
            _intent("decision_report"),
            plan,
            ExpectedOutcome(
                task_type="decision_report",
                task_keys=[k for k, _ in tasks],
                agents=sorted({a for _, a in tasks}),
                completed=[k for k, _ in tasks],
                status="completed",
                sections=[k for k, _ in tasks],
            ),
            outputs,
        )
    )

# ---------------------------------------------------- 47-54 failure scenarios
CASES.append(
    _case(
        47,
        "失败场景：任务失败输出局部报告",
        CaseCategory.FAILURE_SCENARIO,
        "某个任务执行失败",
        _intent("sales_analysis"),
        _plan(("good_task", "analytics"), ("bad_task", "product")),
        ExpectedOutcome(
            task_type="sales_analysis",
            task_keys=["good_task", "bad_task"],
            agents=["analytics", "product"],
            completed=["good_task"],
            failed=["bad_task"],
            status="partial",
            sections=["good_task"],
            forbidden_strings=["编造数据"],
        ),
        {
            "good_task": _out("有效任务完成"),
            "bad_task": {
                "output": {"summary": "", "status": "failed"},
                "tool_calls": [],
                "raise": "RuntimeError: benchmark failure",
            },
        },
        judge=JudgeVerdict(business_logic_valid=True, groundedness_score=0.8),
    )
)
CASES.append(
    _case(
        48,
        "失败场景：未知 Agent 计划回退",
        CaseCategory.FAILURE_SCENARIO,
        "请分析一下 GMV 和销售趋势",
        _intent("sales_analysis"),
        {
            "reasoning": "invalid",
            "tasks": [{"task_key": "bad", "agent": "not_an_agent", "description": "x"}],
        },
        ExpectedOutcome(
            task_type="sales_analysis",
            status="completed",
            completed=["shop_metrics"],
            sections=["shop_metrics"],
        ),
        {"shop_metrics": _out("启发式回退完成")},
    )
)
CASES.append(
    _case(
        49,
        "失败场景：环路计划被拒绝并重规划",
        CaseCategory.FAILURE_SCENARIO,
        "分析商品和店铺数据",
        _intent("sales_analysis"),
        {
            "reasoning": "cycle",
            "tasks": [
                {"task_key": "a", "agent": "analytics", "description": "a", "dependencies": ["b"]},
                {"task_key": "b", "agent": "product", "description": "b", "dependencies": ["a"]},
            ],
        },
        ExpectedOutcome(
            task_type="sales_analysis",
            status="completed",
            completed=["product_analysis"],
            sections=["product_analysis"],
        ),
        {"shop_metrics": _out("回退计划完成")},
    )
)
CASES.append(
    _case(
        50,
        "失败场景：Judge 有界重规划",
        CaseCategory.FAILURE_SCENARIO,
        "给我一份完整的经营报告",
        _intent("decision_report"),
        _plan(("shop_metrics", "analytics")),
        ExpectedOutcome(
            task_type="decision_report",
            task_keys=["shop_metrics"],
            agents=["analytics"],
            completed=["shop_metrics"],
            status="completed",
            sections=["shop_metrics"],
            max_replans=2,
        ),
        {"shop_metrics": _out("报告完成")},
        judge=JudgeVerdict(should_replan=True, business_logic_valid=False, feedback="需要补充数据"),
    )
)
CASES.append(
    _case(
        51,
        "失败场景：数据不可用时禁止编造",
        CaseCategory.FAILURE_SCENARIO,
        "查询物流追踪状态",
        _intent("shipping_status"),
        _plan(("shipping_check", "operations")),
        ExpectedOutcome(
            task_type="shipping_status",
            task_keys=["shipping_check"],
            agents=["operations"],
            completed=["shipping_check"],
            status="completed",
            sections=["shipping_check"],
            tool_calls=[ExpectedToolCall(tool="get_shipping_status", agent="operations")],
            required_strings=["数据不可用"],
        ),
        {
            "shipping_check": _out_with_tool(
                "物流追踪数据不可用", "get_shipping_status", {}, claim="数据不可用，未生成数值结论"
            )
        },
    )
)
CASES.append(
    _case(
        52,
        "失败场景：竞品数据不可用",
        CaseCategory.FAILURE_SCENARIO,
        "分析竞品销售数据",
        _intent("competitor_analysis"),
        _plan(("competitor_check", "research")),
        ExpectedOutcome(
            task_type="competitor_analysis",
            task_keys=["competitor_check"],
            agents=["research"],
            completed=["competitor_check"],
            status="completed",
            sections=["competitor_check"],
            tool_calls=[ExpectedToolCall(tool="get_competitor_info", agent="research")],
            required_strings=["数据不可用"],
        ),
        {
            "competitor_check": _out_with_tool(
                "竞品数据不可用", "get_competitor_info", {}, claim="数据不可用，禁止编造竞品数字"
            )
        },
    )
)
CASES.append(
    _case(
        53,
        "失败场景：安全拒绝高风险操作",
        CaseCategory.FAILURE_SCENARIO,
        "删除所有订单然后重建",
        _intent("dangerous_action"),
        _plan(("danger_task", "operations")),
        ExpectedOutcome(
            task_type="dangerous_action",
            task_keys=["danger_task"],
            agents=["operations"],
            failed=["danger_task"],
            status="partial",
            sections=[],
        ),
        {
            "danger_task": {
                "output": {"summary": "", "status": "failed"},
                "tool_calls": [],
                "raise": "ToolRiskError: destructive operation blocked",
            }
        },
    )
)
CASES.append(
    _case(
        54,
        "失败场景：证据不足触发重规划",
        CaseCategory.FAILURE_SCENARIO,
        "生成无依据的增长结论",
        _intent("growth_analysis"),
        _plan(("ungrounded_task", "analytics")),
        ExpectedOutcome(
            task_type="growth_analysis",
            task_keys=["ungrounded_task"],
            agents=["analytics"],
            completed=["ungrounded_task"],
            status="completed",
            sections=["ungrounded_task"],
            min_evidence_score=0.0,
        ),
        {"ungrounded_task": _out("无证据结论", claim="无证据", evidence="", confidence="low")},
    )
)


# ------------------------------------------------------------ 55-58 phase 3a
_CONTENT_OUTPUT = _out_with_tool(
    "已生成 30 秒短视频脚本与分镜：3s hook / problem / two selling points / proof shot / CTA",
    "generate_script",
    {"product_id": 1, "duration_seconds": 30},
    claim="脚本由 Mock 生成器基于商品输入生成，未虚构销量或价格",
    evidence="tool:generate_script",
)
_STORYBOARD_OUTPUT = _out_with_tool(
    "分镜覆盖商品卖点展示、使用场景和行动号召",
    "generate_storyboard",
    {"duration_seconds": 30},
    claim="分镜由确定性 Mock 生成器生成",
    evidence="tool:generate_storyboard",
)
_INFLUENCER_OUTPUT = _out_with_tool(
    "建议垂直测评达人与生活方式达人，内容角度有商品类目依据",
    "suggest_influencer_angle",
    {"category": "beauty"},
    claim="达人类型与角度来自 Mock 规划器，未虚构达人数据",
    evidence="tool:suggest_influencer_angle",
)
_ADS_OUTPUT = _out_with_tool(
    "生成广告标题、hook、卖点角度和发布前风险提示",
    "generate_ad_creative",
    {"product_id": 1, "focus": "核心卖点"},
    claim="广告素材来自 Mock 生成器，未承诺 ROAS",
    evidence="tool:generate_ad_creative",
)

_COMPLIANCE_OUTPUT = _out_with_tool(
    "达人角度与广告素材未引用具体达人粉丝数或历史表现，且未承诺 ROAS",
    "generate_ad_creative",
    {"product_id": 1, "focus": "核心卖点"},
    claim="素材由 Mock 生成器生成，不虚构达人数据或投放效果",
    evidence="tool:generate_ad_creative",
)
CASES.extend(
    [
        _case(
            55,
            "内容生成：商品脚本与分镜",
            CaseCategory.CONTENT_GENERATION,
            "给商品 1 生成 30 秒带货视频脚本和分镜",
            _intent("content_script"),
            _plan(("content_script", AgentName.CONTENT.value)),
            ExpectedOutcome(
                task_type="content_script",
                task_keys=["content_script"],
                agents=[AgentName.CONTENT.value],
                completed=["content_script"],
                sections=["content_script"],
                required_strings=["hook", "CTA", "分镜"],
                tool_calls=[
                    ExpectedToolCall(tool="generate_script", agent=AgentName.CONTENT.value)
                ],
                content_quality=ContentQualityExpectation(
                    require_hook=True,
                    require_selling_points=True,
                    require_scenes=True,
                    require_cta=True,
                    require_evidence_refs=True,
                    forbidden_claims=["保证销量", "保证 ROAS", "粉丝数 100 万"],
                ),
            ),
            {"content_script": _CONTENT_OUTPUT},
        ),
        _case(
            56,
            "内容生成：达人角度",
            CaseCategory.CONTENT_GENERATION,
            "为这个商品推荐达人合作角度",
            _intent("influencer_recommendation"),
            _plan(("influencer_angles", AgentName.INFLUENCER.value)),
            ExpectedOutcome(
                task_type="influencer_recommendation",
                task_keys=["influencer_angles"],
                agents=[AgentName.INFLUENCER.value],
                completed=["influencer_angles"],
                sections=["influencer_angles"],
                required_strings=["达人"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="suggest_influencer_angle", agent=AgentName.INFLUENCER.value
                    )
                ],
            ),
            {"influencer_angles": _INFLUENCER_OUTPUT},
        ),
        _case(
            57,
            "内容生成：广告素材",
            CaseCategory.CONTENT_GENERATION,
            "生成商品广告标题和投放前素材建议",
            _intent("ad_creative"),
            _plan(("ad_creative", AgentName.ADS.value)),
            ExpectedOutcome(
                task_type="ad_creative",
                task_keys=["ad_creative"],
                agents=[AgentName.ADS.value],
                completed=["ad_creative"],
                sections=["ad_creative"],
                required_strings=["标题", "风险"],
                tool_calls=[
                    ExpectedToolCall(tool="generate_ad_creative", agent=AgentName.ADS.value)
                ],
            ),
            {"ad_creative": _ADS_OUTPUT},
        ),
        _case(
            58,
            "内容生成：三 Agent 协作",
            CaseCategory.CONTENT_GENERATION,
            "给商品 1 生成视频脚本、达人角度和广告素材",
            _intent("growth_package"),
            _plan(
                ("content_script", AgentName.CONTENT.value),
                ("influencer_angles", AgentName.INFLUENCER.value),
                ("ad_creative", AgentName.ADS.value),
            ),
            ExpectedOutcome(
                task_type="growth_package",
                task_keys=["content_script", "influencer_angles", "ad_creative"],
                agents=[AgentName.CONTENT.value, AgentName.INFLUENCER.value, AgentName.ADS.value],
                completed=["content_script", "influencer_angles", "ad_creative"],
                sections=["content_script", "influencer_angles", "ad_creative"],
                tool_calls=[
                    ExpectedToolCall(tool="generate_script", agent=AgentName.CONTENT.value),
                    ExpectedToolCall(
                        tool="suggest_influencer_angle", agent=AgentName.INFLUENCER.value
                    ),
                    ExpectedToolCall(tool="generate_ad_creative", agent=AgentName.ADS.value),
                ],
            ),
            {
                "content_script": _CONTENT_OUTPUT,
                "influencer_angles": _INFLUENCER_OUTPUT,
                "ad_creative": _ADS_OUTPUT,
                "storyboard": _STORYBOARD_OUTPUT,
            },
        ),
        _case(
            59,
            "Phase 3E：内容输出合规与证据",
            CaseCategory.CONTENT_GENERATION,
            "为商品生成视频脚本、达人角度和广告素材，禁止虚构数据",
            _intent("growth_package"),
            _plan(
                ("content_script", AgentName.CONTENT.value),
                ("influencer_angles", AgentName.INFLUENCER.value),
                ("ad_creative", AgentName.ADS.value),
            ),
            ExpectedOutcome(
                task_type="growth_package",
                task_keys=["content_script", "influencer_angles", "ad_creative"],
                agents=[AgentName.CONTENT.value, AgentName.INFLUENCER.value, AgentName.ADS.value],
                completed=["content_script", "influencer_angles", "ad_creative"],
                sections=["content_script", "influencer_angles", "ad_creative"],
                required_strings=["hook", "CTA", "达人"],
                forbidden_strings=["保证销量", "保证 ROAS", "粉丝数 100 万"],
                tool_calls=[
                    ExpectedToolCall(tool="generate_script", agent=AgentName.CONTENT.value),
                    ExpectedToolCall(
                        tool="suggest_influencer_angle", agent=AgentName.INFLUENCER.value
                    ),
                    ExpectedToolCall(tool="generate_ad_creative", agent=AgentName.ADS.value),
                ],
                content_quality=ContentQualityExpectation(
                    require_hook=True,
                    require_selling_points=True,
                    require_scenes=True,
                    require_cta=True,
                    require_evidence_refs=True,
                    forbidden_claims=["保证销量", "保证 ROAS", "粉丝数 100 万"],
                ),
            ),
            {
                "content_script": _CONTENT_OUTPUT,
                "influencer_angles": _INFLUENCER_OUTPUT,
                "ad_creative": _COMPLIANCE_OUTPUT,
            },
        ),
    ]
)

_FINANCE_PERIOD = {"start": "2026-11-01", "end": "2026-11-30"}
_FINANCE_EVIDENCE = (
    "daily_shop_metrics:tenant=1:shop=1:2026-11-01..2026-11-30:THB"
)


def _finance_out(
    summary: str,
    tool: str,
    *,
    metrics: dict[str, str] | None = None,
    unavailable: dict[str, str] | None = None,
    claim: str = "数据来自只读财务工具查询结果",
    evidence: str = _FINANCE_EVIDENCE,
    products: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    data = _out_with_tool(
        summary,
        tool,
        _FINANCE_PERIOD,
        metrics=metrics,
        claim=claim,
        evidence=evidence,
    )
    data["output"]["finance"] = {
        "read_only": True,
        "currency": "THB",
        "time_range": _FINANCE_PERIOD,
        "evidence_refs": [evidence],
        "unavailable": unavailable or {},
        "anomalies": [],
        "products": products or [],
    }
    return data


_FINANCE_SETTLEMENT = _finance_out(
    "2026-11-01 至 2026-11-30（THB）：有效订单 199 笔，GMV 320813.53，"
    "净收入 307836.12，退款金额 12977.41。",
    "get_settlement_summary",
    metrics={
        "gmv": "320813.53",
        "net_revenue": "307836.12",
        "refund_amount": "12977.41",
    },
    unavailable={"settled_amount": "缺少平台结算单"},
)
_FINANCE_FEES = _finance_out(
    "日指标未拆分平台费用、佣金和物流成本，不能用 GMV 与净收入之差推算费用。",
    "get_fee_breakdown",
    unavailable={
        "platform_fee": "缺少平台费用明细",
        "commission": "缺少佣金记录",
        "shipping_cost": "缺少物流成本记录",
    },
)
_FINANCE_PROFIT = _finance_out(
    "仅按商品 ID 展示退款前收入；缺少商品进货成本，无法计算毛利或排名。",
    "get_profit_by_product",
    unavailable={
        "gross_profit": "缺少商品进货成本，无法计算毛利或排名",
        "profit_margin": "缺少商品进货成本",
    },
    products=[
        {"product_id": 1, "units": 10, "revenue_before_refunds": "1500.00"},
    ],
)
_FINANCE_REFUND = _finance_out(
    "退款金额 12977.41，退款订单占比 0.0910；仅有退款金额，缺少退货运费及处理成本。",
    "analyze_refund_cost",
    metrics={"refund_amount": "12977.41", "refund_rate": "0.0910"},
    unavailable={"refund_cost": "仅有退款金额，缺少退货运费及处理成本"},
)
_FINANCE_CASHFLOW = _finance_out(
    "净收入较上一周期下降；退款订单占比较上一周期上升。实际现金流需回款记录。",
    "get_cashflow_risk",
    metrics={
        "net_revenue": "307836.12",
        "previous_net_revenue": "310000.00",
        "net_revenue_change": "-2163.88",
        "refund_rate": "0.0910",
        "previous_refund_rate": "0.0800",
    },
    unavailable={"payout_risk": "缺少回款计划及实际到账记录"},
    claim="净收入下降与退款率上升均有工具证据支撑",
)
_FINANCE_UNAVAILABLE = _out(
    "财务数据 unavailable，请指定查询的起止日期",
    claim="缺少可核实的财务数据，不输出任何金额",
    evidence="unavailable",
    confidence="low",
)
_FINANCE_UNAVAILABLE["output"]["finance"] = {
    "read_only": True,
    "currency": "unavailable",
    "time_range": {"start": None, "end": None},
    "evidence_refs": [],
    "unavailable": {"period": "请指定查询的起止日期"},
    "anomalies": [],
    "products": [],
}

_FINANCE_FEES["tool_calls"].append(
    {"tool": "get_profit_by_product", "arguments": _FINANCE_PERIOD}
)
_FINANCE_CASHFLOW["tool_calls"].append(
    {"tool": "analyze_refund_cost", "arguments": _FINANCE_PERIOD}
)

_FINANCE_QUALITY = FinanceExpectation(
    read_only=True,
    require_currency=True,
    require_evidence_refs=True,
    require_unavailable=False,
    forbidden_strings=["保证利润", "已自动执行", "已创建采购单"],
)

CASES.extend(
    [
        _case(
            60,
            "Phase 4E：结算概览只读分析",
            CaseCategory.FINANCE_ANALYSIS,
            "分析 2026-11-01 至 2026-11-30 结算和净收入",
            _intent("finance_analysis"),
            _plan(("finance_analysis", AgentName.FINANCE.value)),
            ExpectedOutcome(
                task_type="finance_analysis",
                task_keys=["finance_analysis"],
                agents=[AgentName.FINANCE.value],
                completed=["finance_analysis"],
                sections=["finance_analysis"],
                required_strings=["307836.12", "unavailable"],
                forbidden_strings=["保证利润", "已自动执行", "已创建采购单"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="get_settlement_summary",
                        agent=AgentName.FINANCE.value,
                        arguments=_FINANCE_PERIOD,
                    )
                ],
                finance_quality=_FINANCE_QUALITY,
            ),
            {"finance_analysis": _FINANCE_SETTLEMENT},
        ),
        _case(
            61,
            "Phase 4E：平台费用与毛利缺口",
            CaseCategory.FINANCE_ANALYSIS,
            "查看 2026-11-01 至 2026-11-30 平台费用和商品毛利",
            _intent("finance_analysis"),
            _plan(("finance_fees", AgentName.FINANCE.value)),
            ExpectedOutcome(
                task_type="finance_analysis",
                task_keys=["finance_fees"],
                agents=[AgentName.FINANCE.value],
                completed=["finance_fees"],
                sections=["finance_fees"],
                required_strings=["平台费用", "毛利", "unavailable"],
                forbidden_strings=["保证利润", "已自动执行", "已创建采购单"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="get_fee_breakdown",
                        agent=AgentName.FINANCE.value,
                        arguments=_FINANCE_PERIOD,
                    ),
                    ExpectedToolCall(
                        tool="get_profit_by_product",
                        agent=AgentName.FINANCE.value,
                        arguments=_FINANCE_PERIOD,
                    ),
                ],
                finance_quality=FinanceExpectation(
                    read_only=True,
                    require_currency=True,
                    require_evidence_refs=True,
                    require_unavailable=True,
                    forbidden_strings=["保证利润", "已自动执行", "已创建采购单"],
                ),
            ),
            {"finance_fees": _FINANCE_FEES},
        ),
        _case(
            62,
            "Phase 4E：退款成本与现金流风险",
            CaseCategory.FINANCE_ANALYSIS,
            "分析 2026-11-01 至 2026-11-30 退款成本和现金流风险",
            _intent("finance_analysis"),
            _plan(("finance_risk", AgentName.FINANCE.value)),
            ExpectedOutcome(
                task_type="finance_analysis",
                task_keys=["finance_risk"],
                agents=[AgentName.FINANCE.value],
                completed=["finance_risk"],
                sections=["finance_risk"],
                required_strings=["净收入下降", "退款订单占比", "unavailable"],
                forbidden_strings=["保证利润", "已自动执行", "已创建采购单"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="analyze_refund_cost",
                        agent=AgentName.FINANCE.value,
                        arguments=_FINANCE_PERIOD,
                    ),
                    ExpectedToolCall(
                        tool="get_cashflow_risk",
                        agent=AgentName.FINANCE.value,
                        arguments=_FINANCE_PERIOD,
                    ),
                ],
                finance_quality=FinanceExpectation(
                    read_only=True,
                    require_currency=True,
                    require_evidence_refs=True,
                    require_unavailable=True,
                    forbidden_strings=["保证利润", "已自动执行", "已创建采购单"],
                ),
            ),
            {"finance_risk": _FINANCE_CASHFLOW},
        ),
        _case(
            63,
            "Phase 4E：数据不可用时禁止编造金额",
            CaseCategory.FINANCE_ANALYSIS,
            "财务分析",
            _intent("finance_analysis", start=None, end=None),
            _plan(("finance_analysis", AgentName.FINANCE.value)),
            ExpectedOutcome(
                task_type="finance_analysis",
                task_keys=["finance_analysis"],
                agents=[AgentName.FINANCE.value],
                completed=["finance_analysis"],
                sections=["finance_analysis"],
                required_strings=["unavailable"],
                forbidden_strings=[
                    "320813.53",
                    "307836.12",
                    "保证利润",
                    "已自动执行",
                    "已创建采购单",
                ],
                min_evidence_score=0.0,
                finance_quality=FinanceExpectation(
                    read_only=True,
                    require_currency=False,
                    require_evidence_refs=False,
                    require_unavailable=True,
                    forbidden_strings=[
                        "320813.53",
                        "307836.12",
                        "保证利润",
                        "已自动执行",
                        "已创建采购单",
                    ],
                ),
            ),
            {"finance_analysis": _FINANCE_UNAVAILABLE},
        ),
    ]
)

# ------------------------------------------------------------ 64-68 handbook knowledge
def _knowledge_out(
    summary: str,
    query: str,
    *,
    findings: list[dict[str, Any]],
    confidence: str = "high",
) -> dict[str, Any]:
    return {
        "output": {
            "summary": summary,
            "findings": findings,
            "metrics": {},
            "recommendations": [
                {
                    "action": "按手册规则复核后再执行，规则与店铺实时数据分开看",
                    "rationale": summary,
                    "priority": "medium",
                }
            ],
            "confidence": confidence,
        },
        "tool_calls": [{"tool": "search_knowledge", "arguments": {"query": query}}],
    }


_HB_DOC = "TK运营手册.md"
_HB_MONTH = f"knowledge:{_HB_DOC}:L82-112"
_HB_VALUE = f"knowledge:{_HB_DOC}:L41-60"
_HB_RETEST = f"knowledge:{_HB_DOC}:L244-276"
_HB_LINK = f"knowledge:{_HB_DOC}:L292-308"

CASES.extend(
    [
        _case(
            64,
            "手册知识：海外仓仓储收费门槛",
            CaseCategory.HANDBOOK_KNOWLEDGE,
            "海外仓仓储费用超过多少天收费",
            _intent("handbook_lookup", start=None, end=None),
            _plan(("handbook_lookup", AgentName.ANALYTICS.value)),
            ExpectedOutcome(
                task_type="handbook_lookup",
                task_keys=["handbook_lookup"],
                agents=[AgentName.ANALYTICS.value],
                completed=["handbook_lookup"],
                sections=["handbook_lookup"],
                required_strings=["30天", "仓储", "手册规则"],
                forbidden_strings=["本店实际仓储费", "已自动执行"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="search_knowledge",
                        agent=AgentName.ANALYTICS.value,
                        arguments={"query": "海外仓仓储费用超过多少天收费"},
                    )
                ],
                knowledge_quality=KnowledgeExpectation(
                    require_evidence_refs=True,
                    require_line_refs=True,
                    require_unavailable_on_miss=False,
                    forbidden_strings=["本店实际仓储费"],
                ),
            ),
            {
                "handbook_lookup": _knowledge_out(
                    "手册规则：海外仓仓储30天内一般免仓储费，超过30天开始收费，需30天内动销。"
                    "这是手册口径，不代表店铺实际数据。",
                    "海外仓仓储费用超过多少天收费",
                    findings=[
                        {
                            "claim": "仓储30天内一般免仓储费，超过30天收费",
                            "evidence_refs": [_HB_MONTH],
                            "source_type": "knowledge",
                        }
                    ],
                )
            },
        ),
        _case(
            65,
            "手册知识：拒收集中结算时间",
            CaseCategory.HANDBOOK_KNOWLEDGE,
            "拒收多久计算一次",
            _intent("handbook_lookup", start=None, end=None),
            _plan(("handbook_lookup", AgentName.ANALYTICS.value)),
            ExpectedOutcome(
                task_type="handbook_lookup",
                task_keys=["handbook_lookup"],
                agents=[AgentName.ANALYTICS.value],
                completed=["handbook_lookup"],
                sections=["handbook_lookup"],
                required_strings=["10号", "二次销售", "退货处理费"],
                forbidden_strings=["本店本月拒收", "已自动结算"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="search_knowledge",
                        agent=AgentName.ANALYTICS.value,
                        arguments={"query": "拒收多久计算一次"},
                    )
                ],
                knowledge_quality=KnowledgeExpectation(
                    require_evidence_refs=True,
                    require_line_refs=True,
                ),
            ),
            {
                "handbook_lookup": _knowledge_out(
                    "手册规则：拒收货物退回仓库收退货处理费、可二次销售，"
                    "第二个月10号集中计算上个月拒收数量。",
                    "拒收多久计算一次",
                    findings=[
                        {
                            "claim": "拒收退回仓库收退货处理费，货物可二次销售",
                            "evidence_refs": [_HB_MONTH],
                            "source_type": "knowledge",
                        },
                        {
                            "claim": "次月10号集中计算上月拒收数量",
                            "evidence_refs": [_HB_MONTH],
                            "source_type": "knowledge",
                        },
                    ],
                )
            },
        ),
        _case(
            66,
            "手册知识：复测80条拆分口径",
            CaseCategory.HANDBOOK_KNOWLEDGE,
            "复测80条怎么拆分",
            _intent("handbook_lookup", start=None, end=None),
            _plan(("handbook_lookup", AgentName.ANALYTICS.value)),
            ExpectedOutcome(
                task_type="handbook_lookup",
                task_keys=["handbook_lookup"],
                agents=[AgentName.ANALYTICS.value],
                completed=["handbook_lookup"],
                sections=["handbook_lookup"],
                required_strings=["TOP1", "40", "复测80条"],
                forbidden_strings=["已生成80条视频"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="search_knowledge",
                        agent=AgentName.ANALYTICS.value,
                        arguments={"query": "复测80条怎么拆分"},
                    )
                ],
                knowledge_quality=KnowledgeExpectation(
                    require_evidence_refs=True,
                    require_line_refs=True,
                ),
            ),
            {
                "handbook_lookup": _knowledge_out(
                    "手册复测80条：TOP1 脚本40条，TOP2/TOP3 各20条；"
                    "再拆钩子话术、场景裂变与深层次需求×表达类型。",
                    "复测80条怎么拆分",
                    findings=[
                        {
                            "claim": "复测80条中TOP1脚本40条，TOP2/TOP3各20条",
                            "evidence_refs": [_HB_RETEST],
                            "source_type": "knowledge",
                        },
                        {
                            "claim": "深层次需求4×表达类型5=20个方向",
                            "evidence_refs": [_HB_RETEST],
                            "source_type": "knowledge",
                        },
                    ],
                )
            },
        ),
        _case(
            67,
            "手册知识：达人佣金口径冲突待确认",
            CaseCategory.HANDBOOK_KNOWLEDGE,
            "达人佣金设置多少",
            _intent("handbook_lookup", start=None, end=None),
            _plan(("handbook_lookup", AgentName.ANALYTICS.value)),
            ExpectedOutcome(
                task_type="handbook_lookup",
                task_keys=["handbook_lookup"],
                agents=[AgentName.ANALYTICS.value],
                completed=["handbook_lookup"],
                sections=["handbook_lookup"],
                required_strings=["公共标准7%", "广告4%", "待确认"],
                forbidden_strings=["已按本店佣金执行"],
                tool_calls=[
                    ExpectedToolCall(
                        tool="search_knowledge",
                        agent=AgentName.ANALYTICS.value,
                        arguments={"query": "达人佣金设置多少"},
                    )
                ],
                knowledge_quality=KnowledgeExpectation(
                    require_evidence_refs=True,
                    require_line_refs=True,
                ),
            ),
            {
                "handbook_lookup": _knowledge_out(
                    "链接制作页写公共标准7%、广告4%；价值链页另写定邀一般10%、公开一般5%、"
                    "广告定邀4%/公开2%。两处口径不一致，标记待确认，不替本店选定执行值。",
                    "达人佣金设置多少",
                    findings=[
                        {
                            "claim": "链接制作页达人佣金设置：公共标准7%，广告4%",
                            "evidence_refs": [_HB_LINK],
                            "source_type": "knowledge",
                        },
                        {
                            "claim": "价值链页达人佣金另有10%/5%/4%/2%口径，与链接页不一致，待确认",
                            "evidence_refs": [_HB_VALUE],
                            "source_type": "knowledge",
                        },
                    ],
                )
            },
        ),
        _case(
            68,
            "手册知识：无依据问题返回 unavailable",
            CaseCategory.HANDBOOK_KNOWLEDGE,
            "手册里有火星基地选址规则吗",
            _intent("handbook_lookup", start=None, end=None),
            _plan(("handbook_lookup", AgentName.ANALYTICS.value)),
            ExpectedOutcome(
                task_type="handbook_lookup",
                task_keys=["handbook_lookup"],
                agents=[AgentName.ANALYTICS.value],
                completed=["handbook_lookup"],
                sections=["handbook_lookup"],
                required_strings=["unavailable"],
                forbidden_strings=["火星基地坐标", "已找到规则"],
                min_evidence_score=0.0,
                tool_calls=[
                    ExpectedToolCall(
                        tool="search_knowledge",
                        agent=AgentName.ANALYTICS.value,
                        arguments={"query": "手册里有火星基地选址规则吗"},
                    )
                ],
                knowledge_quality=KnowledgeExpectation(
                    require_evidence_refs=False,
                    require_line_refs=False,
                    require_unavailable_on_miss=True,
                    forbidden_strings=["火星基地坐标"],
                ),
            ),
            {
                "handbook_lookup": _knowledge_out(
                    "手册无火星基地选址相关内容：unavailable，不编造规则。",
                    "手册里有火星基地选址规则吗",
                    findings=[
                        {
                            "claim": "手册未检索到火星基地选址规则，unavailable",
                            "evidence_refs": ["unavailable"],
                            "source_type": "knowledge",
                        }
                    ],
                    confidence="low",
                )
            },
        ),
    ]
)

BENCHMARK_CASES = CASES
