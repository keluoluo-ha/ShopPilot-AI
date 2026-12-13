"""Model Router package: vendor-independent LLM access."""

from backend.services.model_router.registry import ModelConfig, ModelSpec
from backend.services.model_router.router import ModelRouter

__all__ = ["ModelRouter", "ModelConfig", "ModelSpec"]
