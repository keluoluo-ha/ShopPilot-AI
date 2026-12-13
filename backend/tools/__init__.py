"""Tool Gateway: registry, permissions, execution and audit."""

from backend.tools.catalog import build_default_registry, get_tool_registry, tool_specs_as_dicts
from backend.tools.gateway import ToolCallRecord, ToolGateway, ToolResult
from backend.tools.registry import (
    ToolContext,
    ToolPermissionError,
    ToolRegistry,
    ToolRiskError,
    ToolSpec,
)

__all__ = [
    "ToolGateway",
    "ToolResult",
    "ToolCallRecord",
    "ToolRegistry",
    "ToolSpec",
    "ToolContext",
    "ToolPermissionError",
    "ToolRiskError",
    "build_default_registry",
    "get_tool_registry",
    "tool_specs_as_dicts",
]
