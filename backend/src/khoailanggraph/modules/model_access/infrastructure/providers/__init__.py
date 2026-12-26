"""The providers of the models, by the name before the colon of a model id.

A provider is an adapter: what is special about its library stays in its module. To add one, write
its class and name it here.
"""

from khoailanggraph.modules.model_access.domain.call_failures import EarlyFinish
from khoailanggraph.modules.model_access.infrastructure.providers.anthropic import (
    AnthropicModelProvider,
)
from khoailanggraph.modules.model_access.infrastructure.providers.contract import (
    ModelProvider,
    ModelSpec,
)
from khoailanggraph.modules.model_access.infrastructure.providers.openai import OpenAIModelProvider

# Also speaks to every other provider that serves the same protocol at its own address.
OPENAI_COMPATIBLE: ModelProvider = OpenAIModelProvider()

PROVIDERS: dict[str, ModelProvider] = {
    "openai": OPENAI_COMPATIBLE,
    "anthropic": AnthropicModelProvider(),
}

__all__ = [
    "OPENAI_COMPATIBLE",
    "PROVIDERS",
    "AnthropicModelProvider",
    "EarlyFinish",
    "ModelProvider",
    "ModelSpec",
    "OpenAIModelProvider",
]
