"""The cursor of the interview loop: which persona the interviews hear now.

The graph has no `advance_persona` node: the cursor lives in state, and the interviewer node is its
only writer. The cursor holds the keys of the personas heard in this round, not the list of
personas: the list is read from the project when a step runs, so that a persona added or deleted at
a review is heard or left out. Transcripts stay in the artifact store; rework re-opens a completed
round and the transcripts are kept (a new round appends fresh, iteration-marked messages)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition.kinds import (
    PERSONA,
    PERSONA_CATALOG,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import project_items

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.application.ports import (
        EntryReader,
        ItemRecord,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REState,
        REStateUpdate,
    )


def personas_of(entries: EntryReader, project_id: str) -> list[ItemRecord]:
    """The personas of the project as they are now, in the order of the catalog."""
    return project_items(entries, project_id, PERSONA_CATALOG, PERSONA)


def next_persona(state: REState, entries: EntryReader) -> ItemRecord | None:
    """The first persona of the project that this round has not heard, or None when every one
    was. A state saved before the cursor held keys has none heard."""
    heard = set(state.get("heard_personas", []))
    return next(
        (entry for entry in personas_of(entries, state["project_id"]) if entry["key"] not in heard),
        None,
    )


def active_persona(state: REState, entries: EntryReader) -> ItemRecord:
    """The persona the interview hears now.

    Raises LookupError when every persona was heard: a node must never ask or answer on behalf of
    a persona that does not exist.
    """
    persona = next_persona(state, entries)
    if persona is None:
        msg = "every persona of the project was heard in this round"
        raise LookupError(msg)
    return persona


def interviews_complete(state: REState) -> bool:
    """The interviews of the round are over: the interviewer found nobody left to hear."""
    return bool(state["interviewer_stop"])


def open_cycle_update() -> REStateUpdate:
    """Cursor writes that re-open a completed round at its first persona and turn; transcripts are
    kept, and the new round appends to them."""
    return {"heard_personas": [], "interview_turn": 0, "interviewer_stop": False}


def exceeded_max_turns(state: REState, *, turns_per_persona: int) -> bool:
    """The active persona used all its allowed question-answer turns."""
    return int(state["interview_turn"]) >= turns_per_persona


def advance_update(state: REState, persona: ItemRecord) -> REStateUpdate:
    """Cursor writes that count `persona` as heard and begin the next one at its first turn."""
    return {
        "heard_personas": [*state.get("heard_personas", []), persona["key"]],
        "interview_turn": 0,
        "interviewer_stop": False,
    }
