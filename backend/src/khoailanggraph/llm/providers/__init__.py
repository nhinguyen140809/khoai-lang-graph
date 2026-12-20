"""The providers of the models, by the name before the colon of a model id.

A provider is an adapter: what is special about its library stays in its module. To add one, write
its class and name it here.
"""

from khoailanggraph.llm.providers.anthropic import AnthropicModelProvider
from khoailanggraph.llm.providers.contract import EarlyFinish, ModelProvider, ModelSpec
from khoailanggraph.llm.providers.openai import OpenAIModelProvider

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
