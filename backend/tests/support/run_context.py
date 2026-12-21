"""The context of a run for a test that walks the graph or calls a node without the executor."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.agents.requirements_engineering.definition import agent_roles
from khoailanggraph.agents.requirements_engineering.run_context import RunContext
from khoailanggraph.llm import ModelClients
from khoailanggraph.settings import DecisionProvider, DecisionSettings, get_settings
from support.fake_data import DEMO_INTENT
from support.fake_search import demo_research_search
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.agents.requirements_engineering.ports import ArtifactSink, DirectiveSink

# Every role answers with the scripted model of the tests.
SCRIPTED_MODELS = dict.fromkeys(agent_roles(), "fake:demo")
# The clients of the models with the limits of the config of the app.
CLIENTS = ModelClients(get_settings().llm)
# As many messages of an interview as a model reads in that config.
INTERVIEW_MESSAGES_READ = get_settings().runs.history_max_interview_messages
# The limits of the agents in the config of the app.
AGENT_LIMITS = get_settings().agents
# No decision model reviews the agents unless a test asks for one.
NO_DECISIONS = DecisionSettings(decision_provider=DecisionProvider.OFF)


def fake_run_context(
    sink: ArtifactSink | None = None,
    directives: DirectiveSink | None = None,
    models: Mapping[str, str] = SCRIPTED_MODELS,
    decisions: DecisionSettings = NO_DECISIONS,
) -> RunContext:
    """A run that answers the demo idea with scripted models, writing to memory."""
    return RunContext(
        run_id="run-1",
        artifact_sink=sink if sink is not None else InMemoryArtifactSink(),
        directive_sink=directives if directives is not None else InMemoryDirectiveSink(),
        models=models,
        clients=CLIENTS,
        research_search=demo_research_search,
        project_documents=lambda _project_id: [],
        pending_messages=[{"id": "m0", "content": DEMO_INTENT}],
        max_interview_messages=INTERVIEW_MESSAGES_READ,
        decisions=decisions,
        limits=AGENT_LIMITS,
    )
