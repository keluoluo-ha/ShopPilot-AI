"""Deterministic in-memory provider for tests (no network)."""

from __future__ import annotations

from typing import Any

from backend.services.model_router.providers.base import (
    BaseProvider,
    ChatResult,
    Message,
    ToolSpec,
    Usage,
)


class FakeProvider(BaseProvider):
    """Returns canned responses so the router and agents can be tested offline."""

    provider_name = "fake"

    def __init__(
        self,
        *,
        model_name: str = "fake-model",
        reply: str = "fake response",
        tool_calls: list[dict[str, Any]] | None = None,
        fail_times: int = 0,
    ) -> None:
        self.model_name = model_name
        self._reply = reply
        self._tool_calls = tool_calls or []
        self._fail_times = fail_times
        self.calls: list[list[Message]] = []

    async def chat(
        self,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> ChatResult:
        from backend.services.model_router.providers.base import (
            ProviderUnavailableError,
            ToolCall,
        )

        self.calls.append(messages)
        if self._fail_times > 0:
            self._fail_times -= 1
            raise ProviderUnavailableError("fake provider transient failure")
        usage = Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15)
        return ChatResult(
            content=self._reply,
            tool_calls=[ToolCall(**tc) for tc in self._tool_calls],
            usage=usage,
            provider=self.provider_name,
            model=self.model_name,
            latency_ms=1,
        )

