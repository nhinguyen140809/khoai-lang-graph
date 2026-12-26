"""A workflow whose runs walk a graph gives a graph for each published version, and that graph has
every node of the version, so a run paused at a review of an earlier version resumes."""

from __future__ import annotations

import pytest

from khoailanggraph.modules import workflow
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.modules.workflow.workflows import REQUIREMENTS_ENGINEERING

PUBLISHED_VERSIONS = range(1, wf.latest_definition().version + 1)


@pytest.mark.parametrize("version", PUBLISHED_VERSIONS)
def test_the_graph_of_a_version_has_every_node_of_that_version(version: int) -> None:
    published = wf.definition_at(version)
    assert published is not None

    nodes = set(REQUIREMENTS_ENGINEERING.graph_for(version).get_graph().nodes)

    assert set(published.graph.nodes()) <= nodes


def test_a_run_walks_the_graph_of_its_workflow_and_version() -> None:
    latest = wf.latest_definition()

    graph = workflow.graph_of(latest.name, latest.version)

    assert graph is not None


def test_a_version_that_was_never_published_has_no_graph() -> None:
    latest = wf.latest_definition()

    with pytest.raises(ValueError, match="has no version"):
        workflow.graph_of(latest.name, latest.version + 1)


def test_a_workflow_that_answers_in_the_request_walks_no_graph() -> None:
    with pytest.raises(ValueError, match="does not walk a graph"):
        workflow.graph_of(workflow.ASSISTANCE.name, workflow.ASSISTANCE.version)
