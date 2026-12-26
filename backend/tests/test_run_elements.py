"""The composition root lists the factories of the elements of a run context: one per class, and
one for every element that the nodes read."""

from __future__ import annotations

from khoailanggraph.composition.process_container import ProcessContainer
from khoailanggraph.modules.workflow import InterviewWindow, ResearchSources, ThreadMessages
from khoailanggraph.shared.settings import AgentSettings, DecisionSettings
from support.settings import make_settings

# The elements that the nodes of the requirements workflow ask the run context for.
ELEMENTS_THE_NODES_READ = {
    AgentSettings,
    DecisionSettings,
    InterviewWindow,
    ResearchSources,
    ThreadMessages,
}


def _element_kinds() -> list[type[object]]:
    dependencies = ProcessContainer(settings=make_settings()).run_job_dependencies()
    return [factory.kind() for factory in dependencies.element_factories]


def test_no_two_factories_give_an_element_of_the_same_class() -> None:
    kinds = _element_kinds()

    assert len(kinds) == len(set(kinds))


def test_a_run_is_given_every_element_that_the_nodes_read() -> None:
    assert set(_element_kinds()) >= ELEMENTS_THE_NODES_READ
