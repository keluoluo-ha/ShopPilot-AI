"""Unified LLM provider interface and shared result types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

Role = Literal["system", "user", "assistant", "tool"]


class Message(BaseModel):
    role: Role
    content: str
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None


class ToolSpec(BaseModel):
    """JSON-schema description of a callable tool."""

    name: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatResult(BaseModel):
    content: str
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    provider: str
    model: str
    latency_ms: int = 0
    cost_amount: Decimal = Decimal("0")
    cost_currency: str = "CNY"


class EmbeddingResult(BaseModel):
    embeddings: list[list[float]]
    usage: Usage = Field(default_factory=Usage)
    provider: str
    model: str


class ProviderError(Exception):
    """Base error for provider failures."""


class ProviderAuthError(ProviderError):
    """Invalid or missing credentials."""


class ProviderRateLimitError(ProviderError):
    """Provider throttled the request (retryable)."""


class ProviderTimeoutError(ProviderError):
    """Request timed out (retryable)."""


class ProviderUnavailableError(ProviderError):
    """Provider returned 5xx or is unreachable (retryable)."""


class BaseProvider(ABC):
    """Every LLM vendor adapter implements this interface."""

    provider_name: str
    model_name: str

    @abstractmethod
    async def chat(
        self,
        messages: list[Message],
        *,
        tools: list[ToolSpec] | None = None,
        response_format: dict[str, Any] | None = None,
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> ChatResult: ...

    @abstractmethod
    async def embed(self, texts: list[str]) -> EmbeddingResult: ...

    async def aclose(self) -> None:  # pragma: no cover - optional cleanup
        return None
