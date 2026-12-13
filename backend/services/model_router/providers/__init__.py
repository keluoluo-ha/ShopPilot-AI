"""Provider adapters for the Model Router."""

from backend.services.model_router.providers.base import (
    BaseProvider,
    ChatResult,
    EmbeddingResult,
    Message,
    ToolCall,
    ToolSpec,
    Usage,
)
from backend.services.model_router.providers.deepseek import DeepSeekProvider
from backend.services.model_router.providers.fake import FakeProvider
from backend.services.model_router.providers.glm import GlmProvider
from backend.services.model_router.providers.openai_compatible import (
    OpenAICompatibleProvider,
)
from backend.services.model_router.providers.qwen import QwenProvider

__all__ = [
    "BaseProvider",
    "ChatResult",
    "EmbeddingResult",
    "Message",
    "ToolCall",
    "ToolSpec",
    "Usage",
    "OpenAICompatibleProvider",
    "QwenProvider",
    "DeepSeekProvider",
    "GlmProvider",
    "FakeProvider",
]
