"""The sinks of a run in memory, for a test that walks the graph without a database."""

from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING, Any

from khoailanggraph.domain.change_set import ChangeSet
from khoailanggraph.domain.changes import ArtifactCreated, ItemAdded, LinkAdded
from khoailanggraph.domain.keys import SchemaItemKeys
from khoailanggraph.domain.run_config import RunConfig
from khoailanggraph.domain.statuses import DirectiveSource, StepStatus
from khoailanggraph.modules.workflow.requirements_engineering import (
    DirectiveSink,
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_engineering.entry_reader import StagedEntryReader
from khoailanggraph.modules.workflow.requirements_engineering.ports import (
    ArtifactDirectiveRecord,
    DirectiveItem,
)
from khoailanggraph.modules.workflow.requirements_engineering.step import StepContext
from khoailanggraph.modules.workflow.requirements_engineering.step_changes import StepChanges
from support.in_memory_entries import InMemoryEntryLookup, InMemoryKeyNumbers

if TYPE_CHECKING:
    from khoailanggraph.domain.entries import LinkEntry
    from khoailanggraph.modules.workflow.requirements_engineering.step_result import StepResult


class InMemoryStepResults:
    """The results of the steps of a run over a project that starts empty, with the rules of the
    app.

    Nothing is saved: a whole run is one change set, which every step reads and writes.
    `artifacts`, `items` and `links` show what the run wrote, and `results` what each step handed
    back."""

    def __init__(self) -> None:
        numbers = count(1)
        self.changes = ChangeSet(
            InMemoryEntryLookup(),
            latest_definition().documents.rules(),
            SchemaItemKeys(InMemoryKeyNumbers()),
            lambda: f"entry-{next(numbers):04d}",
        )
        self.results: list[StepResult] = []
        # The node of each result, when the walk of the graph names it.
        self.nodes: list[str] = []
        self.entries = StagedEntryReader(self.changes.entries)

    def keep(self, result: StepResult) -> None:
        self.results.append(result)

    def name_last(self, node: str) -> None:
        """The node that the last result is of."""
        self.nodes.append(node)

    def step(self) -> StepContext:
        """A step over the changes of the run, for a test that calls a helper of a node."""
        return StepContext(
            self.entries,
            None,
            StepChanges(self.changes),
            project_id="project-1",
            run_config=RunConfig(models={}, review_checkpoints=[]),
        )

    @property
    def reports_by_role(self) -> list[dict[str, Any]]:
        """The reports of the steps that succeeded, with the agent role of their node."""
        roles = {
            name: spec.get("agent_role") for name, spec in latest_definition().graph.nodes().items()
        }
        return [
            {"agent_role": roles.get(node), "content": report}
            for node, result in zip(self.nodes, self.results, strict=True)
            if result.status == StepStatus.SUCCEEDED
            for report in result.reports
        ]

    @property
    def artifacts(self) -> list[dict[str, Any]]:
        """The artifacts as they are now, in the order they were created."""
        created = [
            self.changes.entries.artifact(change.artifact.id)
            for change in self.changes.changes
            if isinstance(change, ArtifactCreated)
        ]
        return [
            {
                "artifact_id": artifact.id,
                "project_id": artifact.project_id,
                "kind": artifact.kind,
                "title": artifact.title,
                "summary": artifact.summary,
                "content": artifact.content,
                "subject_id": artifact.subject_id,
                "version": artifact.version,
                "review_status": artifact.review_status,
            }
            for artifact in created
        ]

    @property
    def items(self) -> list[dict[str, Any]]:
        """The items as they are now, in the order they were added."""
        added = [
            self.changes.entries.item(change.item.id)
            for change in self.changes.changes
            if isinstance(change, ItemAdded)
        ]
        return [
            {
                "item_id": item.id,
                "artifact_id": item.artifact_id,
                "project_id": item.project_id,
                "kind": item.kind,
                "key": item.key,
                "content": item.content,
                "version": item.version,
                "review_status": item.review_status,
                "parent_id": item.parent_id,
            }
            for item in added
        ]

    @property
    def links(self) -> list[dict[str, Any]]:
        """The links, in the order they were added, without the ones that were replaced."""
        links: list[LinkEntry] = []
        for change in self.changes.changes:
            if isinstance(change, LinkAdded):
                links = [link for link in links if not change.link.replaces(link)]
                links.append(change.link)
        return [
            {
                "source_id": link.source_id,
                "source_key": self.changes.entries.item(link.source_id).key,
                "target_id": link.target_id,
                "target_key": self.changes.entries.item(link.target_id).key,
                "link_type": link.link_type,
                "source_quote": link.source_quote,
                "quote": link.target_quote,
                "note": link.note,
            }
            for link in links
        ]


class InMemoryDirectiveSink(DirectiveSink):
    """A `DirectiveSink` over a list, for tests and the demo."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def create_directive(  # noqa: PLR0913 - older than the rule
        self,
        run_id: str,
        kind: str,
        *,
        target_node: str,
        source: DirectiveSource,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
    ) -> str:
        directive_id = f"directive-{len(self.rows) + 1:04d}"
        self.rows.append(
            {
                "id": directive_id,
                "run_id": run_id,
                "kind": kind,
                "target_node": target_node,
                "source": source,
                "consumed_by_step_id": None,
                "iteration": iteration,
                "instruction": instruction,
                "items": [dict(item) for item in items],
                "item_ids": [item["item_id"] for item in items],
            }
        )
        return directive_id

    def read_directive(self, directive_id: str) -> ArtifactDirectiveRecord | None:
        row = next((row for row in self.rows if row["id"] == directive_id), None)
        if row is None:
            return None
        return ArtifactDirectiveRecord(
            id=str(row["id"]),
            kind=str(row["kind"]),
            source=DirectiveSource(row["source"]),
            target_node=str(row["target_node"]),
            instruction=str(row["instruction"]),
            iteration=int(row["iteration"]),
            item_ids=[str(entry) for entry in row["item_ids"]],
            consumed=row["consumed_by_step_id"] is not None,
        )
