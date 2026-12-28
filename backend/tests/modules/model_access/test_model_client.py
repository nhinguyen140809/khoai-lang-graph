"""Every answer of a model goes through the client, which sends a wrong one back with the reason."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

import pytest
from langchain_core.messages import AIMessage
from openai import LengthFinishReasonError
from openai.types.chat import ChatCompletion
from pydantic import BaseModel

from khoailanggraph.modules.model_access import ModelCallHooks
from khoailanggraph.modules.model_access.application.client import CheckedModelClient, Choices
from khoailanggraph.modules.model_access.domain.call_failures import ProviderCallError
from khoailanggraph.modules.model_access.infrastructure.factory import ServedModel
from khoailanggraph.modules.model_access.infrastructure.langchain_chat_model import (
    LangChainChatModel,
)
from khoailanggraph.modules.model_access.infrastructure.langchain_messages import langchain_messages
from khoailanggraph.modules.model_access.infrastructure.providers import OpenAIModelProvider
from khoailanggraph.shared.agents.chat_messages import ChatMessage, SystemMessage, UserMessage
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL, ClosedField
from khoailanggraph.shared.agents.validation_issues import InvalidOutputError
from khoailanggraph.shared.texts.vocabulary import Vocabulary
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.modules.usage import UsageTotals

ASKED: list[ChatMessage] = [SystemMessage("You sort."), UserMessage("Sort this.")]
# What the chat model of LangChain receives for `ASKED`.
SENT = langchain_messages(ASKED)


class Sorted(BaseModel):
    text: str
    bin: str


BINS = [ClosedField("bin", Vocabulary(("paper", "glass")))]


class ScriptedModel:
    """Gives one reply after another: a dict is parsed as the schema that is asked for, an error is
    raised. Keeps the last message and the schema of every call."""

    def __init__(self, *replies: object) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[str, list[Any]]] = []
        self.schema: type[BaseModel] = BaseModel

    def with_structured_output(self, schema: type[BaseModel]) -> ScriptedModel:
        self.schema = schema
        return self

    def bind_tools(self, tools: list[type[BaseModel]], **options: object) -> ScriptedModel:
        del tools, options
        return self

    def invoke(self, messages: list[Any], config: object = None) -> object:
        del config
        self.calls.append((self.schema.__name__, messages))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return self.schema.model_validate(reply) if isinstance(reply, dict) else reply


class FakeCallHooks(ModelCallHooks):
    def __init__(self, allowed: int = 100) -> None:
        self.allowed = allowed
        self.recorded = 0

    def before_call(self) -> None:
        if self.allowed == 0:
            msg = "no budget left"
            raise RuntimeError(msg)
        self.allowed -= 1

    def on_text(self, text: str) -> None:
        del text

    def after_call(self, model_id: str, usage: UsageTotals) -> None:
        del model_id, usage
        self.recorded += 1


def _client(model: ScriptedModel, call_hooks: FakeCallHooks | None = None) -> CheckedModelClient:
    served = ServedModel(
        ModelId("fake:one"), cast("BaseChatModel", model), OpenAIModelProvider(), None
    )
    return CheckedModelClient(LangChainChatModel(served), call_hooks, max_attempts=3)


def test_an_output_that_breaks_the_schema_goes_back_with_the_reason() -> None:
    model = ScriptedModel({"text": "a"}, {"text": "a", "bin": "paper"})

    answer = _client(model).structured(ASKED, Sorted, BINS)

    assert answer.bin == "paper"
    (_, first), (_, second) = model.calls
    assert first == SENT
    assert second[:2] == SENT
    assert "`bin`: Field required" in second[-1].content


def test_a_lost_connection_is_tried_again_without_blaming_the_model() -> None:
    model = ScriptedModel(ConnectionError("reset"), {"text": "a", "bin": "paper"})

    _client(model).structured(ASKED, Sorted, BINS)

    assert model.calls[1][1] == SENT


def test_a_turn_of_a_loop_that_lost_its_connection_is_made_again() -> None:
    model = ScriptedModel(ConnectionError("reset"), AIMessage(content="Sorted."))

    reply = _client(model).turn(ASKED, [Sorted])

    assert reply.text == "Sorted."
    assert [sent for _, sent in model.calls] == [SENT, SENT]


def test_an_output_cut_at_the_length_limit_is_asked_for_shorter() -> None:
    cut = LengthFinishReasonError(
        completion=ChatCompletion(
            id="1", choices=[], created=0, model="one", object="chat.completion"
        )
    )
    model = ScriptedModel(cut, {"text": "a", "bin": "paper"})

    _client(model).structured(ASKED, Sorted, BINS)

    assert "Write it shorter" in model.calls[1][1][-1].content


def test_the_model_chooses_a_wrong_value_again_and_the_rest_is_kept() -> None:
    model = ScriptedModel(
        {"text": "a long answer", "bin": "carton"}, {"choices": [{"number": 1, "value": "Paper"}]}
    )

    answer = _client(model).structured(ASKED, Sorted, BINS)

    assert answer == Sorted(text="a long answer", bin="paper")
    schema, messages = model.calls[1]
    assert schema == Choices.__name__
    assert "a long answer" in messages[-2].content
    assert "paper | glass" in messages[-1].content
    assert "carton" in messages[-1].content


def test_the_attempts_cover_writing_and_choosing_together() -> None:
    wrong: dict[str, object] = {"choices": [{"number": 1, "value": "metal"}]}
    model = ScriptedModel({}, {"text": "a", "bin": "carton"}, wrong, wrong)

    with pytest.raises(InvalidOutputError, match="carton"):
        _client(model).structured(ASKED, Sorted, BINS)

    assert len(model.calls) == 3


def test_the_last_error_is_raised_when_no_attempt_is_left() -> None:
    with pytest.raises(InvalidOutputError, match="does not follow the schema"):
        _client(ScriptedModel(None, None, None)).structured(ASKED, Sorted, SCHEMA_SAYS_ALL)
    with pytest.raises(ProviderCallError, match="ConnectionError"):
        _client(ScriptedModel(*[ConnectionError()] * 3)).structured(ASKED, Sorted, SCHEMA_SAYS_ALL)


def test_every_call_is_counted_and_the_budget_stops_the_next_one() -> None:
    call_hooks = FakeCallHooks(allowed=2)
    model = ScriptedModel({}, {"text": "a", "bin": "carton"}, {"choices": []})

    with pytest.raises(RuntimeError, match="no budget left"):
        _client(model, call_hooks).structured(ASKED, Sorted, BINS)

    assert call_hooks.recorded == len(model.calls) == 2
