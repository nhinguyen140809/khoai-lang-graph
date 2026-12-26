"""A workflow whose runs walk a graph gives a blueprint for each published version, and that
blueprint has every node of the version, so a run paused at a review of an earlier version
resumes."""

from __future__ import annotations

import pytest

from khoailanggraph.modules import workflow
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.modules.workflow.workflows import REQUIREMENTS_ENGINEERING

PUBLISHED_VERSIONS = range(1, wf.latest_definition().version + 1)


@pytest.mark.parametrize("version", PUBLISHED_VERSIONS)
def test_the_blueprint_of_a_version_has_every_node_of_that_version(version: int) -> None:
    published = wf.definition_at(version)
    assert published is not None

    blueprint = REQUIREMENTS_ENGINEERING.blueprint_for(version)
    nodes = {node.id for node in blueprint.nodes} | {node_ids.START, node_ids.END}

    assert set(published.graph.nodes()) <= nodes


def test_a_run_walks_the_graph_of_its_workflow_and_version() -> None:
    latest = wf.latest_definition()

    blueprint = workflow.blueprint_of(latest.name, latest.version)

    assert blueprint.nodes


def test_a_version_that_was_never_published_has_no_blueprint() -> None:
    latest = wf.latest_definition()

    with pytest.raises(ValueError, match="has no version"):
        workflow.blueprint_of(latest.name, latest.version + 1)


def test_a_workflow_that_answers_in_the_request_walks_no_graph() -> None:
    with pytest.raises(ValueError, match="does not walk a graph"):
        workflow.blueprint_of(workflow.ASSISTANCE.name, workflow.ASSISTANCE.version)
