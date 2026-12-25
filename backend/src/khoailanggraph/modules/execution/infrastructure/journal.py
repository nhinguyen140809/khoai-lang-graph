"""What a run tells of its work: its events, the notes and the reports of its steps.

It works on the sync session of the workflow, so the graph can call it from its worker thread. Its
events are rows of the run event log, the durable source of the stream; the graph never writes into
an HTTP response.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.artifacts import ChangeJournal
from khoailanggraph.modules.execution.infrastructure.change_sets import run_unit_of_work
from khoailanggraph.modules.runs.infrastructure.tables import RunEventRow, RunStepRow
from khoailanggraph.modules.threads.infrastructure.sequence import add_message_sync
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow, ThreadRow
from khoailanggraph.modules.workflow import ArtifactRef, ItemRef, fit_note, latest_definition
from khoailanggraph.shared.database.json_bytes import json_bytes, read_objects
from khoailanggraph.shared.database.numbering import next_number
from khoailanggraph.shared.database.origin import Actor, Origin
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.run_event_type import RunEventType

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.shared.random_ids import UUID
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import (
        ArtifactId,
        ItemId,
        RunId,
        ThreadId,
        UserId,
    )

# The kinds of note a step may keep. `thinking` is not one of them: no output model produces it,
# because no provider returns a summary of its reasoning, so a note of that kind is dropped here
# rather than kept with a value nothing writes.
STEP_NOTE_KINDS = frozenset({"doing", "finding", "tool"})


def step_note_fields(note: Mapping[str, str]) -> dict[str, str] | None:
    """The kind, the text and, for a note of a tool, the tool of a note to keep; None when the note
    is empty, of an unknown kind, or tells of a tool that the definition does not list."""
    text = fit_note(str(note.get("text", "")))
    kind = str(note.get("kind", ""))
    if not text or kind not in STEP_NOTE_KINDS:
        return None
    if kind != "tool":  # noqa: PLR2004 - older than the rule
        return {"kind": kind, "text": text}
    tool = str(note.get("tool") or "")
    return (
        {"kind": kind, "tool": tool, "text": text}
        if tool in latest_definition().agent_tools.tools()
        else None
    )


class RunJournal(ChangeJournal):
    """Who writes to a project now, and what the client is told of it: the notes, the reports and
    the events of a run. Without a run it keeps no events."""

    def __init__(
        self,
        session: Session,
        *,
        run_id: RunId | None = None,
        user_id: UserId | None = None,
        thread_id: ThreadId | None = None,
    ) -> None:
        self.session = session
        self.run_id = run_id
        self.thread_id = thread_id
        # The agent role of the node that is writing; the user whose decision the writes follow
        # (an approval, an edit at a review), when there is one.
        self.agent_role: AgentRole | None = None
        # The step of the run that is writing: its id goes on every event and every revision.
        self.step_id: UUID | None = None
        self.user_id = user_id
        # What the node wrote since it began: the refs of its report.
        self._touched_artifacts: dict[ArtifactId, None] = {}
        self._touched_items: dict[ItemId, None] = {}

    def begin_node(self, step_id: UUID, agent_role: AgentRole | None) -> None:
        """A node starts in a step: its writes are credited to the step and to its role, and its
        report starts empty."""
        self.step_id = step_id
        self.agent_role = agent_role
        self._touched_artifacts.clear()
        self._touched_items.clear()

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """The notes of the running step: kept with the step, and one `step_note` event for each
        as it is written. Each is shortened to the length of a note; an empty note is left
        out. A note of kind `tool` also names the tool whose use it tells of."""
        if self.run_id is None or self.step_id is None or not notes:
            return
        step = self.session.get(RunStepRow, self.step_id)
        if step is None:
            return
        kept = read_objects(step.notes_json)
        # A note that was sent while the model wrote it comes again with the finished answer.
        known = {(entry["kind"], entry["text"]) for entry in kept}
        for note in notes:
            fields = step_note_fields(note)
            if fields is None or (fields["kind"], fields["text"]) in known:
                continue
            known.add((fields["kind"], fields["text"]))
            kept.append({**fields, "created_at": utcnow().isoformat()})
            self.emit(
                RunEventType.STEP_NOTE,
                {"step_id": str(self.step_id), **fields},
                step_id=self.step_id,
            )
        step.notes_json = json_bytes(kept)
        self.session.flush()

    def add_report(self, content: str) -> None:
        """The report of the node as a message of the thread: the agent says what it did, with
        links to the artifacts and the items it wrote."""
        if self.thread_id is None:
            return
        entries = run_unit_of_work(self.session).entries
        written = [entries.artifact(key) for key in self._touched_artifacts]
        artifacts = [
            ArtifactRef(
                artifact_id=str(entry.id), kind=entry.kind, title=entry.title, version=entry.version
            )
            for entry in written
            if entry is not None
        ]
        items = self.produced()
        add_message_sync(
            self.session,
            self.thread_id,
            lambda sequence: MessageRow(
                thread_id=self.thread_id,
                sequence=sequence,
                run_id=self.run_id,
                author="agent",
                agent_role=self.agent_role,
                content=content,
                artifact_refs_json=json_bytes(artifacts),
                item_refs_json=json_bytes(items),
            ),
        )
        thread = self.session.get(ThreadRow, self.thread_id)
        if thread is not None:
            thread.last_message_at = utcnow()
        self.session.flush()

    def origin(self, *, by_user: bool = False) -> Origin:
        """Who the next write is credited to: the user of a decision, else the running agent."""
        if by_user and self.user_id is not None:
            return Origin(actor=Actor.USER, user_id=self.user_id, run_id=self.run_id)
        return Origin.of_agent(self.agent_role, self.run_id, self.step_id)

    def emit(
        self, event_type: RunEventType, data: dict[str, object], *, step_id: UUID | None = None
    ) -> int:
        """Append one event to the log of the run, for a step or (without one) for the whole
        run, and return its sequence; a journal without a run keeps none."""
        if self.run_id is None:
            return 0
        sequence = self.next_sequence()
        self.session.add(
            RunEventRow(
                run_id=self.run_id,
                sequence=sequence,
                step_id=step_id,
                type=event_type,
                data_json=json_bytes(data),
            )
        )
        self.session.flush()
        return sequence

    def tell(self, event: RunEventType, data: dict[str, object]) -> None:
        """One event of the step that writes."""
        self.emit(event, data, step_id=self.step_id)

    def wrote_artifact(self, artifact_id: ArtifactId) -> None:
        """The node wrote this artifact: its report refers to it."""
        self._touched_artifacts[artifact_id] = None

    def wrote_item(self, item_id: ItemId) -> None:
        """The node wrote this item: its report refers to it."""
        self._touched_items[item_id] = None

    def produced(self) -> list[ItemRef]:
        """The items the node in progress or the last node wrote, as references."""
        entries = run_unit_of_work(self.session).entries
        written = [entries.item(key) for key in self._touched_items]
        return [
            ItemRef(item_id=str(entry.id), kind=entry.kind, key=entry.key, version=entry.version)
            for entry in sorted((e for e in written if e is not None), key=lambda e: e.key)
        ]

    def next_sequence(self) -> int:
        """The next run-event id (increasing per run; resume start)."""
        if self.run_id is None:
            return 0
        return next_number(
            self.session,
            select(func.max(RunEventRow.sequence)).where(RunEventRow.run_id == self.run_id),
        )
