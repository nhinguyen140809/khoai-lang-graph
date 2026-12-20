"""What each step sends to the model: its instructions, its context and the form of its answer.

The files of `model_requests/` show what is sent now; they do not say that it is right. A refactor
leaves them as they are. A change of a prompt, a context or an output model changes them in the
same commit: run this file with `--update-snapshots` and read the diff.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering.definition import agent_roles
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.state import make_initial_state
from support import snapshots
from support.api_helpers import seeded_run
from support.fake_data import DEMO_INTENT, DemoData
from support.fake_llm import FakeChatModel
from support.fake_search import demo_research_search
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink

if TYPE_CHECKING:
    from collections.abc import Sequence

    import pytest
    from httpx import AsyncClient
    from langchain_core.messages import BaseMessage
    from langchain_core.runnables import RunnableConfig

    from khoailanggraph.agents.requirements_engineering.state import REState

FOLDER = Path(__file__).parent / "model_requests"
MODELS = dict.fromkeys(agent_roles(), "fake:demo")
# Where an agent may ask the user before it writes.
ASKS = ["checkpoint_plan", "ask_personas", "ask_spec"]
ASSISTANT = "AssistantStep"


class _AsksNothing(DemoData):
    """Every agent that may ask is asked for its questions and has none, so that no step waits."""

    PersonaQuestionsOutput = staticmethod(DemoData.PlannerQuestionsOutput)


def _state() -> REState:
    config = {
        "models": MODELS,
        "review_checkpoints": ASKS,
        "output_language": "en",
        "max_steps": 200,
        "max_cost_usd": None,
        "parameters": {
            "target_sources_num": 3,
            "target_personas_num": 3,
            "max_personas": 3,
            "max_turns": 6,
            "max_iterations": 2,
        },
    }
    return make_initial_state("project-1", DEMO_INTENT, config, first_run=True)


def _config() -> RunnableConfig:
    return {
        "configurable": {
            "run_id": "run-1",
            "artifact_sink": InMemoryArtifactSink(),
            "directive_sink": InMemoryDirectiveSink(),
            "models": MODELS,
            "research_search": demo_research_search,
            "project_documents": lambda _project_id: [],
            "pending_messages": [{"id": "m0", "content": DEMO_INTENT}],
            "max_interview_messages": 8,
        }
    }


def _text_of(messages: Sequence[BaseMessage], schema: dict[str, Any]) -> str:
    parts = [f"===== {message.type} =====\n{message.content}" for message in messages]
    form = json.dumps(schema, indent=2, ensure_ascii=False)
    return "\n\n".join([*parts, f"===== form of the answer =====\n{form}"]) + "\n"


def _record(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The first request of each kind from now on, by the name of the answer it asks for."""
    requests: dict[str, str] = {}
    answer = FakeChatModel._generate  # noqa: SLF001 - the one place that every request passes

    def recorded(self: FakeChatModel, messages: Sequence[BaseMessage], **kwargs: Any) -> Any:
        schema = self._bound_schema
        assert schema is not None
        if schema.__name__ not in requests:
            requests[schema.__name__] = _text_of(messages, schema.model_json_schema())
        return answer(self, messages, **kwargs)

    monkeypatch.setattr(FakeChatModel, "_generate", recorded)
    return requests


def _check(folder: Path, requests: dict[str, str], request: pytest.FixtureRequest) -> None:
    if request.config.getoption(snapshots.UPDATE_OPTION):
        snapshots.write(folder, requests)

    changed = snapshots.differences(folder, requests)

    assert not changed, (
        "The requests to the model changed. When this is on purpose, run this file with "
        f"{snapshots.UPDATE_OPTION} and read the diff.\n\n" + "\n\n".join(changed)
    )


def test_what_the_workflow_sends_to_the_model_changes_only_on_purpose(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    monkeypatch.setattr(llm_factory, "make_demo_data", lambda _name: _AsksNothing())
    requests = _record(monkeypatch)

    final = build_re_graph().invoke(_state(), config=_config())

    assert final["status"] == "succeeded", final.get("error")
    _check(FOLDER / "requirements_engineering", requests, request)


async def test_what_the_assistant_sends_to_the_model_changes_only_on_purpose(
    file_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    _project_id, thread_id = await seeded_run(file_client)
    requests = _record(monkeypatch)

    sent = await file_client.post(
        f"/api/v1/threads/{thread_id}/messages", json={"content": "What does REQ-001 say?"}
    )

    assert sent.status_code == 201, sent.text
    _check(FOLDER / "assistance", {ASSISTANT: requests[ASSISTANT]}, request)
