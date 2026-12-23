"""Sovereign local AI provider and hardware monitoring package for CASEWEAVE v2."""

from .hardware import HardwareSnapshot, collect_hardware_profile, recommend_models_for_hardware
from .providers import (
    LOCAL_MODEL_CATALOG,
    AIProviderHealth,
    AIProviderResult,
    BaseLocalAIProvider,
    DeterministicLocalProvider,
    LlamaCppLocalProvider,
    ModelUnavailableError,
    OllamaLocalProvider,
    get_ai_provider,
    inspect_all_providers,
)

__all__ = [
    "AIProviderHealth",
    "AIProviderResult",
    "BaseLocalAIProvider",
    "DeterministicLocalProvider",
    "HardwareSnapshot",
    "LOCAL_MODEL_CATALOG",
    "LlamaCppLocalProvider",
    "ModelUnavailableError",
    "OllamaLocalProvider",
    "collect_hardware_profile",
    "get_ai_provider",
    "inspect_all_providers",
    "recommend_models_for_hardware",
]
