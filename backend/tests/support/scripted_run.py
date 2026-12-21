"""A run of the whole graph on the scripted model, without the executor or the API."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.agents.requirements_engineering.definition import agent_roles
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.state import REState, make_initial_state
from support.fake_data import DEMO_INTENT
from support.fake_search import demo_research_search
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink

if TYPE_CHECKING:
    from langchain_core.runnables import RunnableConfig

    from khoailanggraph.agents.requirements_engineering.ports import ArtifactSink

# Every role answers with the scripted model.
ROLES = sorted(agent_roles())


def fake_config(sink: ArtifactSink, directives: InMemoryDirectiveSink) -> RunnableConfig:
    """The config of a run that answers the demo idea, writing to `sink` and `directives`."""
    return {
        "configurable": {
            "run_id": "run-1",
            "artifact_sink": sink,
            "directive_sink": directives,
            "models": dict.fromkeys(ROLES, "fake:demo"),
            "research_search": demo_research_search,
            "project_documents": lambda _project_id: [],
            "pending_messages": [{"id": "m0", "content": DEMO_INTENT}],
            "max_interview_messages": 8,
        }
    }


def run_state(max_turns: int = 6) -> REState:
    """The first state of a run of the demo idea, with no review and small targets."""
    return make_initial_state(
        "project-1",
        DEMO_INTENT,
        {
            "models": dict.fromkeys(ROLES, "fake:demo"),
            "review_checkpoints": [],
            "output_language": "en",
            "max_steps": 200,
            "max_cost_usd": None,
            "parameters": {
                "target_sources_num": 3,
                "target_personas_num": 3,
                "max_personas": 3,
                "max_turns": max_turns,
                "max_iterations": 2,
            },
        },
        first_run=True,
    )


def finished_run(max_turns: int = 6) -> InMemoryArtifactSink:
    """What a whole run of the demo idea wrote; the run must succeed."""
    sink = InMemoryArtifactSink()
    final = build_re_graph().invoke(
        run_state(max_turns), config=fake_config(sink, InMemoryDirectiveSink())
    )
    assert final["status"] == "succeeded", final.get("error")
    return sink
