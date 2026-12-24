"""A run of the whole graph on the scripted model, without the executor or the API."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from khoailanggraph.modules.workflow.requirements_engineering.graph import build_re_graph
from khoailanggraph.modules.workflow.requirements_engineering.state import make_initial_state
from support.fake_data import DEMO_INTENT
from support.in_memory_sinks import InMemoryDirectiveSink, InMemoryStepResults
from support.run_context import SCRIPTED_MODELS, fake_run_context

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_engineering.state import REState


def run_state(max_turns: int = 6) -> REState:
    """The first state of a run of the demo idea, with no review and small targets."""
    return make_initial_state(
        "project-1",
        DEMO_INTENT,
        {
            "models": SCRIPTED_MODELS,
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


def finished_run(max_turns: int = 6) -> InMemoryStepResults:
    """What a whole run of the demo idea wrote; the run must succeed."""
    sink = InMemoryStepResults()
    final: dict[str, Any] = {}
    for mode, chunk in build_re_graph().stream(
        run_state(max_turns),
        context=fake_run_context(sink, InMemoryDirectiveSink()),
        stream_mode=["updates", "values"],
    ):
        # The node of each update names the result that its step handed back just before.
        if mode == "updates":
            for node in chunk:
                sink.name_last(node)
        else:
            final = cast("dict[str, Any]", chunk)
    assert final["status"] == "succeeded", final.get("error")
    return sink
