"""The model client as a chat model of LangChain, so that the agent of LangChain calls the model
through the client: every call keeps the checks, the usage and the cache marks of the client."""

from __future__ import annotations

from typing import TYPE_CHECKING

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import BaseModel, PrivateAttr

from khoailanggraph.shared.agents.library_messages import ai_message, app_messages
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.agents.tools import AgentTool

if TYPE_CHECKING:
    from collections.abc import Sequence

    from langchain_core.callbacks import CallbackManagerForLLMRun
    from langchain_core.language_models import LanguageModelInput
    from langchain_core.messages import AIMessage, BaseMessage
    from langchain_core.runnables import Runnable

    from khoailanggraph.shared.agents.model_client import ModelClient

# The argument under which the bound model keeps the schemas of its tools.
TOOL_SCHEMAS = "tool_schemas"


class ClientChatModel(BaseChatModel):
    """A chat model whose every turn is a turn of the model client.

    The tools are bound by their schemas, which the client sends. The choice of a tool that the
    agent asks for is not sent: the model may answer without a call, and the loop then ends."""

    _client: ModelClient = PrivateAttr()
    _reasoning: ReasoningMode = PrivateAttr(default=ReasoningMode.DEFAULT)

    def __init__(
        self, client: ModelClient, reasoning: ReasoningMode = ReasoningMode.DEFAULT
    ) -> None:
        super().__init__()
        self._client = client
        self._reasoning = reasoning

    @property
    def _llm_type(self) -> str:
        return "model-client"

    def bind_tools(
        self, tools: Sequence[object], *, tool_choice: str | None = None, **kwargs: object
    ) -> Runnable[LanguageModelInput, AIMessage]:
        """The model with the schemas of `tools`, which must be tools of the agent loop."""
        del tool_choice
        return self.bind(**{TOOL_SCHEMAS: [_schema_of(tool) for tool in tools]}, **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: object,
    ) -> ChatResult:
        del stop, run_manager
        reply = self._client.turn(app_messages(messages), _schemas(kwargs), self._reasoning)
        return ChatResult(generations=[ChatGeneration(message=ai_message(reply))])


def _schema_of(tool: object) -> type[BaseModel]:
    if not isinstance(tool, AgentTool):
        msg = f"the model client calls only the tools of the agent loop, not {tool!r}"
        raise TypeError(msg)
    return tool.arguments


def _schemas(bound: dict[str, object]) -> list[type[BaseModel]]:
    schemas = bound.get(TOOL_SCHEMAS, [])
    if not isinstance(schemas, list):
        return []
    return [
        schema for schema in schemas if isinstance(schema, type) and issubclass(schema, BaseModel)
    ]
