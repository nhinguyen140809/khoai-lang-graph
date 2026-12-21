"""The sinks of a run in memory, for a test that walks the graph without a database."""

from __future__ import annotations

from itertools import count
from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering import StepArtifactSink, definition_rules
from khoailanggraph.agents.requirements_engineering.ports import (
    ArtifactDirectiveRecord,
    DirectiveItem,
)
from khoailanggraph.domain.change_set import ChangeSet
from khoailanggraph.domain.changes import ArtifactCreated, ItemAdded, LinkAdded
from khoailanggraph.domain.keys import SchemaItemKeys
from support.in_memory_entries import InMemoryEntryLookup, InMemoryKeyNumbers

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.domain.entries import LinkEntry


class InMemoryStepJournal:
    """Keeps who works and the notes."""

    def __init__(self) -> None:
        self.agent_role: str | None = None
        self.notes: list[dict[str, Any]] = []

    def begin_node(self, agent_role: str | None) -> None:
        self.agent_role = agent_role

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        self.notes.extend({"agent_role": self.agent_role, **note} for note in notes)


class InMemoryArtifactSink(StepArtifactSink):
    """The sink of the app over a project that starts empty, with the rules of the app.

    Nothing is saved: a whole run is one change set. `artifacts`, `items`, `links` and
    `reports_by_role` show what the run wrote."""

    def __init__(self) -> None:
        numbers = count(1)
        self.journal = InMemoryStepJournal()
        self.reports_by_role: list[dict[str, Any]] = []
        super().__init__(
            ChangeSet(
                InMemoryEntryLookup(),
                definition_rules(),
                SchemaItemKeys(InMemoryKeyNumbers()),
                lambda: f"entry-{next(numbers):04d}",
            ),
            self.journal,
        )

    def add_report(self, content: str) -> None:
        super().add_report(content)
        self.reports_by_role.append({"agent_role": self.journal.agent_role, "content": content})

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


class InMemoryDirectiveSink:
    """A `DirectiveSink` over a list, for tests and the demo."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def create_directive(  # noqa: PLR0913 - older than the rule
        self,
        run_id: str,
        kind: str,
        *,
        target_node: str,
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
            target_node=str(row["target_node"]),
            instruction=str(row["instruction"]),
            iteration=int(row["iteration"]),
            item_ids=[str(entry) for entry in row["item_ids"]],
        )
