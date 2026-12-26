"""Scripted tool handlers for the evaluation harness.

These handlers return verified ground truth derived from the seeded demo data,
so benchmark outcomes are deterministic and do not require a live database.
"""

from __future__ import annotations

from typing import Any

from backend.tools.registry import ToolContext

THB_GROUND_TRUTH: dict[tuple[str, str], dict[str, Any]] = {
    ("2026-11-01", "2026-11-30"): {
        "gmv": "320813.53",
        "paid_orders": 199,
        "units": 394,
        "refund": "12977.41",
        "net_revenue": "307836.12",
        "cancelled_orders": 20,
        "days": 30,
    },
    ("2026-11-15", "2026-11-15"): {
        "gmv": "12874.67",
        "paid_orders": 9,
        "units": 15,
        "refund": "0",
        "net_revenue": "12874.67",
        "cancelled_orders": 0,
        "days": 1,
    },
    ("2026-11-16", "2026-11-30"): {
        "gmv": "164152.53",
        "paid_orders": 103,
        "units": 0,
        "refund": "0",
        "net_revenue": "164152.53",
        "cancelled_orders": 0,
        "days": 15,
    },
    ("2026-11-01", "2026-11-15"): {
        "gmv": "156661.00",
        "paid_orders": 96,
        "units": 0,
        "refund": "0",
        "net_revenue": "156661.00",
        "cancelled_orders": 0,
        "days": 15,
    },
}

VN_GROUND_TRUTH: dict[tuple[str, str], dict[str, Any]] = {
    ("2026-11-01", "2026-11-30"): {
        "gmv": "183385556.40",
        "paid_orders": 208,
        "units": 407,
        "refund": "14560264.39",
        "net_revenue": "168825292.01",
        "cancelled_orders": 17,
        "days": 30,
    },
    ("2026-11-15", "2026-11-15"): {
        "gmv": "1925916.99",
        "paid_orders": 3,
        "units": 6,
        "refund": "0",
        "net_revenue": "1925916.99",
        "cancelled_orders": 0,
        "days": 1,
    },
}


def _truth(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    table = VN_GROUND_TRUTH if context.shop_id == 2 else THB_GROUND_TRUTH
    key = (str(args.get("start", "")), str(args.get("end", "")))
    return table.get(
        key,
        {
            "gmv": "0",
            "paid_orders": 0,
            "units": 0,
            "refund": "0",
            "net_revenue": "0",
            "cancelled_orders": 0,
            "days": 0,
        },
    )


async def query_metrics(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    data = _truth(context, args)
    return {
        "currency": context.currency,
        **data,
        "source": "benchmark_ground_truth",
    }


async def decompose_gmv_change(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    cur = _truth(context, {"start": args.get("start"), "end": args.get("end")})
    prev = _truth(context, {"start": args.get("compare_start"), "end": args.get("compare_end")})
    cur_gmv, prev_gmv = float(cur["gmv"]), float(prev["gmv"])
    cur_orders, prev_orders = int(cur["paid_orders"]), int(prev["paid_orders"])
    cur_aov = cur_gmv / cur_orders if cur_orders else 0.0
    prev_aov = prev_gmv / prev_orders if prev_orders else 0.0
    return {
        "current": {"gmv": str(cur_gmv), "orders": cur_orders, "aov": str(cur_aov)},
        "previous": {"gmv": str(prev_gmv), "orders": prev_orders, "aov": str(prev_aov)},
        "delta_gmv": str(cur_gmv - prev_gmv),
        "order_effect": str((cur_orders - prev_orders) * prev_aov),
        "aov_effect": str((cur_aov - prev_aov) * cur_orders),
        "currency": context.currency,
        "source": "benchmark_ground_truth",
    }


async def detect_anomalies(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "anomalies": [],
        "reason": "no outliers in recorded trace",
        "source": "benchmark_ground_truth",
    }


async def search_knowledge(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """In-memory handbook search over the archived Markdown (no DB in benchmarks)."""
    import asyncio
    from pathlib import Path

    from backend.core.config import get_settings
    from backend.services.knowledge import chunk_markdown, evidence_ref, tokenize_query

    query = str(args.get("query", ""))
    limit = min(int(args.get("limit", 5)), 10)
    path = get_settings().handbook_path
    text = await asyncio.to_thread(
        Path(path).read_text, encoding="utf-8", errors="replace"
    )
    name = Path(path).name
    terms = tokenize_query(query)
    scored: list[tuple[float, Any]] = []
    for chunk in chunk_markdown(text):
        haystack = f"{chunk.section_path}\n{chunk.content}".lower()
        score = 0.0
        if len(query.strip()) >= 2 and query.strip().lower() in haystack:
            score += 10.0
        for term in terms:
            score += min(haystack.count(term), 5) * 1.0
            if term in chunk.section_path.lower():
                score += 3.0
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda item: (-item[0], item[1].start_line))
    items = [
        {
            "score": round(score, 3),
            "document": name,
            "version": 1,
            "section_path": chunk.section_path,
            "content": chunk.content,
            "start_line": chunk.start_line,
            "end_line": chunk.end_line,
            "evidence_ref": evidence_ref(name, chunk.start_line, chunk.end_line),
            "source_type": "knowledge",
        }
        for score, chunk in scored[:limit]
    ]
    return {
        "query": query,
        "items": items,
        "evidence_refs": [item["evidence_ref"] for item in items],
        "available": bool(items),
        "source": "benchmark_handbook_markdown",
    }


async def scripted_tool(context: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "items": [],
        "available": False,
        "note": "Recorded benchmark tool response",
        "source": "benchmark_ground_truth",
    }


BENCHMARK_HANDLERS = {
    "search_knowledge": search_knowledge,
    "query_metrics": query_metrics,
    "decompose_gmv_change": decompose_gmv_change,
    "detect_anomalies": detect_anomalies,
    "get_products": scripted_tool,
    "get_product_detail": scripted_tool,
    "compare_products": scripted_tool,
    "calculate_profit_margin": scripted_tool,
    "get_orders": scripted_tool,
    "get_abnormal_orders": scripted_tool,
    "get_inventory": scripted_tool,
    "get_low_stock_products": scripted_tool,
    "get_shipping_status": scripted_tool,
    "get_returns": scripted_tool,
    "search_web": scripted_tool,
    "get_category_trends": scripted_tool,
    "get_competitor_info": scripted_tool,
    "get_product_content_inputs": scripted_tool,
    "analyze_viral_pattern": scripted_tool,
    "generate_script": scripted_tool,
    "generate_storyboard": scripted_tool,
    "suggest_influencer_angle": scripted_tool,
    "generate_ad_creative": scripted_tool,
}


def build_benchmark_registry() -> Any:
    from backend.tools.catalog import get_tool_registry
    from backend.tools.registry import ToolRegistry

    registry = ToolRegistry()
    for tool in get_tool_registry().all():
        registry.register(tool.spec, BENCHMARK_HANDLERS.get(tool.spec.name, scripted_tool))
    return registry
