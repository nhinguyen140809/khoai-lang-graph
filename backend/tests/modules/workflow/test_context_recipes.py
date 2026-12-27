"""What each role reads is written by its recipe: the sections that the prompt names, what changes
least first, and nothing that the role must never read."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest

import khoailanggraph.modules.model_access.infrastructure.factory as llm_factory
from khoailanggraph.modules.workflow import latest_definition
from khoailanggraph.modules.workflow.assistance import definition as assistance
from khoailanggraph.modules.workflow.assistance.context_recipe import ASSISTANT
from khoailanggraph.modules.workflow.prompts import prompt_registry as prompt_loader
from khoailanggraph.modules.workflow.requirements_graph.context.context_recipes import (
    COMMENTS,
    RECIPES,
    USER_MESSAGES,
    recipe_of,
)
from khoailanggraph.shared.agents.context import ContextBuilder, Recipe, SectionRule, Stability
from khoailanggraph.shared.agents.tokens import TokenEstimator
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.observability.tracing import OpenSpan, span
from support.compiled_graphs import compiled_requirements_graph
from support.fake_data import DEMO_INTENT
from support.fake_llm import FakeChatModel
from support.run_context import fake_run_context
from support.traces import kept_spans, named
from support.whole_run import AsksNothing, whole_run_state

if TYPE_CHECKING:
    from collections.abc import Sequence

    from langchain_core.messages import BaseMessage

    from khoailanggraph.modules.workflow.prompts.prompt_registry import LoadedPrompt

RE_PACKAGE = "khoailanggraph.modules.workflow.requirements_graph"
ESTIMATOR = TokenEstimator(4)


def _prompt_of(role: str) -> LoadedPrompt:
    return prompt_loader.load_cached(
        RE_PACKAGE,
        role,
        int(latest_definition().roles.agent_roles()[AgentRole(role)]["prompt_version"]),
    )


def _assistant_prompt() -> LoadedPrompt:
    version = assistance.prompt_version(assistance.ASSISTANT_ROLE)
    return prompt_loader.load_cached(
        "khoailanggraph.modules.workflow.assistance", "assistant", version
    )


def _cases() -> list[tuple[Recipe, LoadedPrompt]]:
    role_catalog = latest_definition().roles
    roles = [
        (recipe_of(AgentRole(role), role_catalog.execution_of(role).mode), _prompt_of(role))
        for role in role_catalog.agent_roles()
    ]
    return [*roles, (ASSISTANT, _assistant_prompt())]


def _ids(case: tuple[Recipe, LoadedPrompt]) -> str:
    return case[0].name


@pytest.mark.parametrize("case", _cases(), ids=_ids)
def test_a_recipe_writes_the_inputs_that_its_prompt_declares(
    case: tuple[Recipe, LoadedPrompt],
) -> None:
    recipe, prompt = case

    assert set(recipe.sections) == {declared.name for declared in prompt.inputs}


@pytest.mark.parametrize("case", _cases(), ids=_ids)
def test_a_prompt_places_what_changes_less_before_what_changes_more(
    case: tuple[Recipe, LoadedPrompt],
) -> None:
    recipe, prompt = case
    texts = {name: name for name in recipe.sections}

    ContextBuilder(ESTIMATOR).build(recipe.sections_of(texts)).check_order(
        prompt.system + prompt.user
    )


def test_every_role_of_the_definition_has_a_recipe() -> None:
    assert set(latest_definition().roles.agent_roles()) == set(RECIPES)


def test_a_role_has_no_recipe_it_is_not_given() -> None:
    with pytest.raises(ValueError, match="no context recipe"):
        recipe_of(AgentRole("nobody"))


@pytest.mark.parametrize(
    ("role", "withheld"),
    [
        ("persona_agent", COMMENTS | USER_MESSAGES),
        ("validator", COMMENTS),
        ("interviewer", COMMENTS),
    ],
)
def test_a_role_is_never_given_what_the_report_keeps_from_it(
    role: str, withheld: frozenset[str]
) -> None:
    assert withheld <= recipe_of(AgentRole(role)).withheld


def test_a_recipe_cannot_take_what_its_reader_must_never_be_given() -> None:
    with pytest.raises(ValueError, match="must never be given"):
        Recipe("reader", {"comments": SectionRule(Stability.STEP)}, COMMENTS)


def test_a_reader_is_given_neither_more_nor_less_than_its_recipe_names() -> None:
    recipe = recipe_of(AgentRole("persona_agent"))
    texts = {name: name for name in recipe.sections}

    with pytest.raises(ValueError, match=r"takes no \['messages'\]"):
        recipe.sections_of({**texts, "messages": "a message of the user"})
    with pytest.raises(ValueError, match=r"lacks \['question'\]"):
        recipe.sections_of({name: text for name, text in texts.items() if name != "question"})


def _requests_of(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """Every request of a whole run, by the name of the answer it asks for."""
    requests: dict[str, list[str]] = {}
    answer = FakeChatModel._generate  # noqa: SLF001 - the one place that every request passes

    def recorded(self: FakeChatModel, messages: Sequence[BaseMessage], **kwargs: Any) -> Any:
        text = "\n".join(str(message.content) for message in messages)
        requests.setdefault(self.answer_name, []).append(text)
        return answer(self, messages, **kwargs)

    monkeypatch.setattr(FakeChatModel, "_generate", recorded)
    monkeypatch.setattr(llm_factory, "make_demo_data", lambda _name: AsksNothing())
    return requests


def test_the_persona_agent_reads_its_own_persona_and_no_message_of_the_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests = _requests_of(monkeypatch)

    with kept_spans() as spans:
        with span("run", {}, span_type=OpenSpan):
            final = compiled_requirements_graph().invoke(
                whole_run_state(), context=fake_run_context()
            )
        events = [event for event in named(spans, "run")[0].events if event.name == "context"]

    assert final["status"] == "succeeded", final.get("error")
    personas = [str(key) for key in final["heard_personas"]]
    answers = requests["PersonaAnswerOutput"]
    assert len(personas) > 1
    assert answers
    for request in answers:
        played = [key for key in personas if key in request]
        assert len(played) == 1, played
        assert DEMO_INTENT not in request
    # Every call of a model records what its reader was given.
    names = {str((event.attributes or {})["khoai.context.name"]) for event in events}
    assert names >= {"persona_agent", "validator", "interviewer"}
    sections = json.loads(str((events[0].attributes or {})["khoai.context.sections"]))
    assert {"name", "stability", "tokens", "left_out", "is_cut"} <= set(sections[0])
