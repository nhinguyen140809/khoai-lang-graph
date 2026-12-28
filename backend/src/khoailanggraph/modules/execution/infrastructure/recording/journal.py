"""What a run tells of its work: its events, the notes and the reports of its steps.

It works on the sync session of the workflow, so the graph can call it from its worker thread. Its
events are rows of the run event log, the durable source of the stream; the graph never writes into
an HTTP response.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.artifacts import Actor, Origin
from khoailanggraph.modules.artifacts.adapters import ChangeJournal
from khoailanggraph.modules.execution.application.walk.ports import RunJournal
from khoailanggraph.modules.execution.infrastructure.recording.change_sets import run_unit_of_work
from khoailanggraph.modules.runs.adapters import run_event_log
from khoailanggraph.modules.threads import ArtifactLink, ItemLink, MessageAuthor, NewMessage
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.modules.workflow import ItemRef, definition_of_run, fit_note, latest_definition
from khoailanggraph.shared.agents.middleware.narration import LoopNoteKind
from khoailanggraph.shared.kernel.aggregate_ids import ItemId
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.runs import RunStep, RunStepStore
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, RunId, ThreadId
    from khoailanggraph.shared.types.user_id import UserId

# The kinds of note a step may keep. `thinking` is not one of them: no output model produces it,
# because no provider returns a summary of its reasoning, so a note of that kind is dropped here
# rather than kept with a value nothing writes.
STEP_NOTE_KINDS = frozenset(LoopNoteKind)


def step_note_fields(note: Mapping[str, str], workflow_version: int) -> dict[str, str] | None:
    """The kind, the text and, for a note of a tool, the tool of a note to keep; None when the note
    is empty, of an unknown kind, or tells of a tool that the definition of the version does not
    list."""
    text = fit_note(str(note.get("text", "")))
    kind = str(note.get("kind", ""))
    if not text or kind not in STEP_NOTE_KINDS:
        return None
    if kind != "tool":  # noqa: PLR2004 - older than the rule
        return {"kind": kind, "text": text}
    tool = str(note.get("tool") or "")
    return (
        {"kind": kind, "tool": tool, "text": text}
        if tool in definition_of_run(workflow_version).agent_tools.tools()
        else None
    )


class SqlRunJournal(ChangeJournal, RunJournal):
    """Who writes to a project now, and what the client is told of it: the notes, the reports and
    the events of a run. Without a run it keeps no events."""

    def __init__(  # noqa: PLR0913 - keyword arguments of one run
        self,
        session: Session,
        *,
        run_id: RunId | None = None,
        user_id: UserId | None = None,
        thread_id: ThreadId | None = None,
        step_store: RunStepStore | None = None,
        workflow_version: int | None = None,
    ) -> None:
        self.session = session
        self._events = run_event_log(session)
        self.run_id = run_id
        self._step_store = step_store
        self._workflow_version = workflow_version
        self.thread_id = thread_id
        # The agent role of the node that is writing; the user whose decision the writes follow
        # (an approval, an edit at a review), when there is one.
        self.agent_role: AgentRole | None = None
        # The step of the run that is writing: its id goes on every event and every revision. None
        # between two steps, when the writes belong to the whole run.
        self.step: RunStep | None = None
        self.user_id = user_id
        # What the node wrote since it began: the refs of its report.
        self._touched_artifacts: dict[ArtifactId, None] = {}
        self._touched_items: dict[ItemId, None] = {}

    def _notes_version(self) -> int:
        """The version whose tools a note may tell of: that of the run, else the latest."""
        return (
            latest_definition().version
            if self._workflow_version is None
            else self._workflow_version
        )

    @property
    def step_id(self) -> UUID | None:
        """The step of the run that is writing; None between two steps."""
        return None if self.step is None else self.step.id

    def begin_node(self, step: RunStep, agent_role: AgentRole | None) -> None:
        """A node starts in a step: its writes are credited to the step and to its role, and its
        report starts empty."""
        self.step = step
        self.agent_role = agent_role
        self._touched_artifacts.clear()
        self._touched_items.clear()

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """The notes of the running step: kept with the step, and one `step_note` event for each
        as it is written. Each is shortened to the length of a note; an empty note is left
        out. A note of kind `tool` also names the tool whose use it tells of."""
        step = self.step
        if self.run_id is None or step is None or self._step_store is None or not notes:
            return
        kept = [dict(note) for note in step.notes]
        # A note that was sent while the model wrote it comes again with the finished answer.
        known = {(entry["kind"], entry["text"]) for entry in kept}
        for note in notes:
            fields = step_note_fields(note, self._notes_version())
            if fields is None or (fields["kind"], fields["text"]) in known:
                continue
            known.add((fields["kind"], fields["text"]))
            kept.append({**fields, "created_at": utcnow().isoformat()})
            self.emit(
                RunEventType.STEP_NOTE,
                {"step_id": str(step.id), **fields},
                step_id=step.id,
            )
        step.keep_notes(kept)
        self._step_store.save(step)
        self.session.flush()

    def add_report(self, content: str) -> None:
        """The report of the node as a message of the thread: the agent says what it did, with
        links to the artifacts and the items it wrote."""
        if self.thread_id is None:
            return
        entries = run_unit_of_work(self.session).entries
        written = [entries.artifact(key) for key in self._touched_artifacts]
        artifact_links = tuple(
            ArtifactLink(
                artifact_id=entry.id, kind=entry.kind, title=entry.title, version=entry.version
            )
            for entry in written
            if entry is not None
        )
        item_links = tuple(
            ItemLink(
                item_id=ItemId(UUID(item["item_id"])),
                kind=item["kind"],
                key=item["key"],
                version=item["version"],
            )
            for item in self.produced()
        )
        thread_message_store(self.session).writes.post(
            self.thread_id,
            NewMessage(
                author=MessageAuthor.AGENT,
                content=content,
                run_id=self.run_id,
                agent_role=self.agent_role,
                artifact_links=artifact_links,
                item_links=item_links,
            ),
        )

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
        return self._events.append(self.run_id, event_type, data, step_id)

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
