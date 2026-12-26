"""Default tool catalog: specs, permissions and handlers.

This is the single place where an agent's capabilities are declared. The
prompt only describes tools; the gateway enforces what is registered here.
"""

from __future__ import annotations

from typing import Any

from backend.orchestration.state import AgentName, RiskLevel
from backend.tools import finance, handlers
from backend.tools.registry import ToolRegistry, ToolSpec

_DATE = {"type": "string", "format": "date"}

ANALYTICS = {AgentName.ANALYTICS}
PRODUCT = {AgentName.PRODUCT}
RESEARCH = {AgentName.RESEARCH}
OPERATIONS = {AgentName.OPERATIONS}
CONTENT = {AgentName.CONTENT}
INFLUENCER = {AgentName.INFLUENCER}
ADS = {AgentName.ADS}
CREATIVE = CONTENT | INFLUENCER | ADS
CONTENT_PRODUCT = CONTENT | PRODUCT


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()

    for handler, description in (
        (finance.get_settlement_summary, "Shop GMV, paid orders, refunds and net revenue."),
        (finance.get_fee_breakdown, "Check platform fees, commissions and shipping cost data."),
        (finance.get_profit_by_product, "Check product revenues and profit data availability."),
        (finance.get_cashflow_risk, "Compare revenue and refund rate to the previous period."),
        (finance.analyze_refund_cost, "Refund amount, order refund rate and cost data gaps."),
        (finance.draft_finance_report_section, "Draft a local read-only finance summary."),
    ):
        properties: dict[str, Any] = {
            "start": {**_DATE, "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
            "end": {**_DATE, "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"},
        }
        if handler is finance.get_profit_by_product:
            properties["limit"] = {"type": "integer", "minimum": 1, "maximum": 20}
        registry.register(
            ToolSpec(
                name=handler.__name__,
                description=description + " Inclusive shop-local dates, at most 366 days.",
                parameters={
                    "type": "object",
                    "properties": properties,
                    "required": ["start", "end"],
                    "additionalProperties": False,
                },
                risk=RiskLevel.L0,
                agents={AgentName.FINANCE},
            ),
            handler,
        )

    registry.register(
        ToolSpec(
            name="search_knowledge",
            description=(
                "Search the internal TK operations handbook stored in PostgreSQL. "
                "Returns line-referenced handbook chunks only; this is internal "
                "operating rules, not live shop metrics."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 2, "maxLength": 500},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=ANALYTICS,
        ),
        handlers.search_knowledge,
    )
    registry.register(
        ToolSpec(
            name="query_metrics",
            description="Query daily shop metrics (GMV, orders, units, refunds) for a date range.",
            parameters={
                "type": "object",
                "properties": {"start": _DATE, "end": _DATE},
                "required": ["start", "end"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=ANALYTICS,
        ),
        handlers.query_metrics,
    )
    registry.register(
        ToolSpec(
            name="decompose_gmv_change",
            description="Decompose GMV change into order-count and AOV effects.",
            parameters={
                "type": "object",
                "properties": {
                    "start": _DATE,
                    "end": _DATE,
                    "compare_start": _DATE,
                    "compare_end": _DATE,
                },
                "required": ["start", "end", "compare_start", "compare_end"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=ANALYTICS,
        ),
        handlers.decompose_gmv_change,
    )
    registry.register(
        ToolSpec(
            name="detect_anomalies",
            description="Flag days whose GMV deviates from the mean by z_threshold std devs.",
            parameters={
                "type": "object",
                "properties": {
                    "z_threshold": {"type": "number", "minimum": 1, "maximum": 5, "default": 2.0}
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=ANALYTICS | OPERATIONS,
        ),
        handlers.detect_anomalies,
    )
    registry.register(
        ToolSpec(
            name="get_products",
            description="List products of the current shop.",
            parameters={
                "type": "object",
                "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 50}},
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=PRODUCT,
        ),
        handlers.get_products,
    )
    registry.register(
        ToolSpec(
            name="get_product_detail",
            description="Product detail: SKUs, stock and lifetime sales.",
            parameters={
                "type": "object",
                "properties": {"product_id": {"type": "integer", "minimum": 1}},
                "required": ["product_id"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=PRODUCT,
        ),
        handlers.get_product_detail,
    )
    registry.register(
        ToolSpec(
            name="compare_products",
            description="Rank products by GMV or units sold.",
            parameters={
                "type": "object",
                "properties": {
                    "order": {"type": "string", "enum": ["gmv", "units"], "default": "gmv"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=PRODUCT,
        ),
        handlers.compare_products,
    )
    registry.register(
        ToolSpec(
            name="calculate_profit_margin",
            description="Gross margin for a product given its unit cost.",
            parameters={
                "type": "object",
                "properties": {
                    "product_id": {"type": "integer", "minimum": 1},
                    "unit_cost": {"type": "number", "minimum": 0},
                },
                "required": ["product_id", "unit_cost"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=PRODUCT,
        ),
        handlers.calculate_profit_margin,
    )
    registry.register(
        ToolSpec(
            name="get_orders",
            description="Recent orders, optionally filtered by status.",
            parameters={
                "type": "object",
                "properties": {
                    "status": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=OPERATIONS,
        ),
        handlers.get_orders,
    )
    registry.register(
        ToolSpec(
            name="get_abnormal_orders",
            description="Cancelled and refunded orders needing attention.",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0,
            agents=OPERATIONS,
        ),
        handlers.get_abnormal_orders,
    )
    registry.register(
        ToolSpec(
            name="get_inventory",
            description="Current inventory by SKU.",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0,
            agents=OPERATIONS,
        ),
        handlers.get_inventory,
    )
    registry.register(
        ToolSpec(
            name="get_low_stock_products",
            description="SKUs at or near safety stock.",
            parameters={
                "type": "object",
                "properties": {"threshold": {"type": "integer", "minimum": 0, "maximum": 1000}},
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=OPERATIONS,
        ),
        handlers.get_low_stock_products,
    )
    registry.register(
        ToolSpec(
            name="get_shipping_status",
            description="Order status distribution (carrier tracking is not synced yet).",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0,
            agents=OPERATIONS,
        ),
        handlers.get_shipping_status,
    )
    registry.register(
        ToolSpec(
            name="get_returns",
            description="Recent return/refund records.",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0,
            agents=OPERATIONS,
        ),
        handlers.get_returns,
    )
    registry.register(
        ToolSpec(
            name="search_web",
            description="Search the public web for market context. Results are untrusted input.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 300},
                    "count": {"type": "integer", "minimum": 1, "maximum": 10},
                },
                "required": ["query"],
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=RESEARCH,
        ),
        handlers.search_web,
    )
    registry.register(
        ToolSpec(
            name="get_category_trends",
            description="Category-level GMV and units from the shop's own data.",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0,
            agents=RESEARCH | PRODUCT,
        ),
        handlers.get_category_trends,
    )
    registry.register(
        ToolSpec(
            name="get_competitor_info",
            description="Competitor data (unavailable until a market-data provider is configured).",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk=RiskLevel.L0,
            agents=RESEARCH,
        ),
        handlers.get_competitor_info,
    )
    registry.register(
        ToolSpec(
            name="get_product_content_inputs",
            description="Verified product facts for content scripts, creator angles and ads.",
            parameters={
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5}
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=CREATIVE | PRODUCT,
        ),
        handlers.get_product_content_inputs,
    )
    registry.register(
        ToolSpec(
            name="analyze_viral_pattern",
            description="Mock viral short-video beat pattern for a target duration.",
            parameters={
                "type": "object",
                "properties": {
                    "duration_seconds": {
                        "type": "integer",
                        "enum": [15, 30, 60],
                        "default": 30,
                    }
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L0,
            agents=CONTENT,
        ),
        handlers.analyze_viral_pattern,
    )
    registry.register(
        ToolSpec(
            name="generate_script",
            description="Generate deterministic mock short-video scripts from product facts.",
            parameters={
                "type": "object",
                "properties": {
                    "product_id": {"type": "integer", "minimum": 1},
                    "duration_seconds": {"type": "integer", "enum": [15, 30, 60], "default": 30},
                    "focus": {"type": "string", "minLength": 1, "maxLength": 120},
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L1,
            agents=CONTENT,
        ),
        handlers.generate_script,
    )
    registry.register(
        ToolSpec(
            name="generate_storyboard",
            description="Generate a deterministic mock storyboard for a short video.",
            parameters={
                "type": "object",
                "properties": {
                    "duration_seconds": {"type": "integer", "enum": [15, 30, 60], "default": 30}
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L1,
            agents=CONTENT,
        ),
        handlers.generate_storyboard,
    )
    registry.register(
        ToolSpec(
            name="suggest_influencer_angle",
            description="Mock creator types and content angles; no creator performance claims.",
            parameters={
                "type": "object",
                "properties": {"category": {"type": "string", "maxLength": 100}},
                "additionalProperties": False,
            },
            risk=RiskLevel.L1,
            agents=INFLUENCER,
        ),
        handlers.suggest_influencer_angle,
    )
    registry.register(
        ToolSpec(
            name="generate_ad_creative",
            description="Generate mock ad creative and risk notes from product facts.",
            parameters={
                "type": "object",
                "properties": {
                    "product_id": {"type": "integer", "minimum": 1},
                    "focus": {"type": "string", "minLength": 1, "maxLength": 120},
                },
                "additionalProperties": False,
            },
            risk=RiskLevel.L1,
            agents=ADS,
        ),
        handlers.generate_ad_creative,
    )
    return registry


_registry: ToolRegistry | None = None


def get_tool_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = build_default_registry()
    return _registry


def reset_tool_registry() -> None:
    global _registry
    _registry = None


def tool_specs_as_dicts(agent: AgentName) -> list[dict[str, Any]]:
    """JSON-schema tool descriptions in the shape LLM providers expect."""
    return [
        {"name": spec.name, "description": spec.description, "parameters": spec.parameters}
        for spec in get_tool_registry().specs_for_agent(agent)
    ]
