"""The variant of the evaluation without grounding: no document is read, and the personas rest
on the idea and the plan only. Everything after the personas is the default workflow."""

from typing import Any, cast

from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink
from test_workflow import fake_config, fresh_models, run_state  # noqa: F401 - a fixture


def _no_search(*_args: object) -> list[dict[str, object]]:
    msg = "the variant without grounding must not search"
    raise AssertionError(msg)


def test_the_run_without_grounding_reads_no_document_and_still_delivers() -> None:
    sink = InMemoryArtifactSink()
    config = fake_config(sink, InMemoryDirectiveSink())
    config["configurable"]["research_search"] = _no_search
    config["configurable"]["project_documents"] = _no_search

    visited: list[str] = []
    final: dict[str, Any] = {}
    graph = build_re_graph(grounded=False)
    for mode, payload in graph.stream(
        run_state(), stream_mode=["updates", "values"], config=config
    ):
        if mode == "values":
            final = cast("dict[str, Any]", payload)
        else:
            visited.extend(payload)

    assert final["status"] == "succeeded", final.get("error")
    assert "corpus_builder" not in visited
    assert "stakeholder_miner" not in visited
    assert sink.read_artifact("project-1", "research_corpus") is None
    personas = [item for item in sink.items if item["kind"] == "persona"]
    assert personas
    assert all(not item["content"]["evidence"] for item in personas)
    assert all(not item["content"]["grounded_in"] for item in personas)
    assert not [link for link in sink.links if link["link_type"] == "grounded_in"]
    assert sink.read_artifact("project-1", "requirement_specification")
    assert sink.read_artifact("project-1", "product_backlog")
