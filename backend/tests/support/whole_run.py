"""A whole run of the demo idea in which no agent waits for the user, for a test that reads every
request that the run sends to a model."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_engineering.state import make_initial_state
from support.fake_data import DEMO_INTENT, DemoData
from support.run_context import SCRIPTED_MODELS

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_engineering.state import REState

# Where an agent may ask the user before it writes.
ASKS = ["checkpoint_plan", "ask_personas", "ask_spec"]


class AsksNothing(DemoData):
    """Every agent that may ask is asked for its questions and has none, so that no step waits."""

    PersonaQuestionsOutput = staticmethod(DemoData.PlannerQuestionsOutput)


def whole_run_state() -> REState:
    """The first run of the demo idea, in English, with every checkpoint that asks turned on."""
    config = {
        "models": SCRIPTED_MODELS,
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
