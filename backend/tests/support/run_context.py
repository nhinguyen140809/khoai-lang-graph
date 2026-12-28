"""The context of a run for a test that walks the graph or calls a node without the executor."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.execution.adapters import HookedModelClients
from khoailanggraph.modules.model_access.adapters import load_registry, model_clients
from khoailanggraph.modules.workflow import (
    DecisionProvider,
    DecisionProviders,
    DecisionSettings,
    InterviewWindow,
    ResearchSources,
    RunContext,
    ThreadMessages,
    WorkflowVersion,
    latest_definition,
)
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.types.model_id import ModelId
from support.fake_data import DEMO_INTENT
from support.fake_search import demo_research_search
from support.in_memory_sinks import InMemoryDirectiveSink, InMemoryStepResults

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow import DirectiveSink

# Every role answers with the scripted model of the tests.
SCRIPTED_MODELS = dict.fromkeys(
    (AgentRole(role) for role in latest_definition().roles.agent_roles()), ModelId("fake:demo")
)
# As many messages of an interview as a model reads in the config of the app.
INTERVIEW_MESSAGES_READ = get_settings().runs.history_max_interview_messages
# The limits of the agents in the config of the app.
AGENT_LIMITS = get_settings().agents
# No decision model reviews the agents unless a test asks for one.
NO_DECISIONS = DecisionSettings(decision_provider=DecisionProvider.OFF)


def fake_run_context(
    steps: InMemoryStepResults | None = None,
    directives: DirectiveSink | None = None,
    models: Mapping[AgentRole, ModelId] = SCRIPTED_MODELS,
    decisions: DecisionSettings = NO_DECISIONS,
) -> RunContext:
    """A run that answers the demo idea with scripted models, writing to memory."""
    steps = steps if steps is not None else InMemoryStepResults()
    return RunContext(
        run_id="run-1",
        changes=steps.changes,
        keep_result=steps.keep,
        directive_sink=directives if directives is not None else InMemoryDirectiveSink(),
        model_clients=HookedModelClients(
            model_clients(load_registry(get_settings().llm), get_settings().llm), models, None
        ),
    ).with_elements(
        WorkflowVersion(latest_definition().version),
        ResearchSources(demo_research_search, lambda _project_id: []),
        ThreadMessages(pending=[{"id": "m0", "content": DEMO_INTENT}]),
        InterviewWindow(INTERVIEW_MESSAGES_READ),
        decisions,
        DecisionProviders(),
        AGENT_LIMITS,
    )
