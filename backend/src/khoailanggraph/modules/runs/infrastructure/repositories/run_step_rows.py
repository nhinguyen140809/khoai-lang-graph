"""The mapping between a step of a run and its row in `run_steps`, for the stores of a walk and
the repositories of a request alike."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain.run_step import RunStep
from khoailanggraph.shared.database.json_bytes import (
    json_bytes,
    json_bytes_with_text,
    read_object,
    read_objects,
)
from khoailanggraph.shared.kernel.step_recap import StepRecap

if TYPE_CHECKING:
    from khoailanggraph.modules.runs.infrastructure.tables import RunStepRow


def run_step_of_row(row: RunStepRow) -> RunStep:
    """The step that a row keeps."""
    return RunStep(
        id=row.id,
        run_id=row.run_id,
        sequence=row.sequence,
        node=row.node,
        agent_role=row.agent_role,
        stage=row.stage,
        status=row.status,
        iteration=row.iteration,
        subject_item_id=row.subject_item_id,
        model_id=row.model_id,
        llm_calls=row.llm_calls,
        notes=tuple(MappingProxyType(note) for note in read_objects(row.notes_json)),
        produced=tuple(MappingProxyType(entry) for entry in read_objects(row.produced_json)),
        error=row.error,
        started_at=row.started_at,
        finished_at=row.finished_at,
        recap=None if row.recap_json is None else StepRecap.of_json(read_object(row.recap_json)),
        step_seq=row.step_seq,
    )


def write_step(row: RunStepRow, step: RunStep) -> None:
    """Write the fields of a step that change while it runs and when it ends."""
    row.status = step.status
    row.model_id = step.model_id
    row.llm_calls = step.llm_calls
    row.notes_json = json_bytes([dict(note) for note in step.notes])
    row.produced_json = json_bytes_with_text([dict(entry) for entry in step.produced])
    row.error = step.error
    row.finished_at = step.finished_at
    row.recap_json = None if step.recap is None else json_bytes(step.recap.as_json())
