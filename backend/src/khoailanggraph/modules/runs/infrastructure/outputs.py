"""The API shapes of runs, steps, interrupts, directives and the saved workflow state, made from
their rows."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.artifacts import item_directory
from khoailanggraph.modules.runs.infrastructure import schemas
from khoailanggraph.modules.workflow import (
    DirectiveItemRole,
    NodeId,
    QuestionSource,
    StageName,
    checkpoint_purpose,
    definition_of_run,
)
from khoailanggraph.shared.database.json_bytes import read_list, read_object, read_objects
from khoailanggraph.shared.types.aggregate_ids import ItemId

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pydantic import JsonValue
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.modules.runs.infrastructure.tables import (
        DirectiveRow,
        HumanDecisionRow,
        InterruptRow,
        RunRow,
        RunStepRow,
    )


def run_output(run: Run) -> schemas.Run:
    """A run with every field that the API shows of it."""
    failure = run.failure
    return schemas.Run(
        id=str(run.id),
        thread_id=str(run.thread_id),
        project_id=str(run.project_id),
        number=run.number,
        started_by=str(run.started_by),
        workflow_name=run.workflow_name,
        workflow_version=run.workflow_version,
        status=run.status,
        current_stage=run.current_stage,
        iteration_count=run.iteration_count,
        run_config=schemas.RunConfig.model_validate(dict(run.config)),
        retry_of_run_id=str(run.retry_of_run_id) if run.retry_of_run_id else None,
        error=(
            None
            if failure is None
            else schemas.RunError(
                code=failure.code,
                message=str(failure.message),
                stage=StageName(str(failure.stage)),
            )
        ),
        usage=schemas.Usage.model_validate(dict(run.usage)),
        step_count=run.step_count,
        last_event_id=run.last_event_id,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def interrupt_output(
    row: InterruptRow, decision: HumanDecisionRow | None, workflow_version: int
) -> schemas.Interrupt:
    """An interrupt with its options, questions and decision, its purpose read from the definition
    version of its run; a question written without a source is one of the definition."""
    questions = read_objects(row.questions_json)
    return schemas.Interrupt(
        id=str(row.id),
        run_id=str(row.run_id),
        step_id=str(row.step_id) if row.step_id else None,
        node=row.node,
        purpose=checkpoint_purpose(
            definition_of_run(workflow_version).graph.nodes().get(NodeId(row.node))
        ),
        prompt=row.prompt,
        options=[
            schemas.InterruptOption.model_validate(option) for option in read_list(row.options_json)
        ],
        questions=[
            schemas.InterruptQuestion.model_validate(
                {"source": QuestionSource.DEFINITION, **question}
            )
            for question in questions
        ],
        review_artifacts=[
            schemas.ArtifactRef.model_validate(ref) for ref in read_list(row.artifacts_json)
        ],
        status=row.status,
        created_at=row.created_at,
        resolved_at=row.resolved_at,
        decision=None
        if decision is None
        else schemas.InterruptDecision(
            option=decision.option,
            feedback=decision.feedback,
            answers={
                key: schemas.QuestionAnswer.model_validate(answer or {})
                for key, answer in read_object(decision.answers_json).items()
            },
            decided_by=str(decision.decided_by) if decision.decided_by else None,
            decided_at=decision.created_at,
        ),
    )


def workflow_state_values(
    state: Mapping[str, object], workflow_version: int
) -> dict[str, JsonValue]:
    """The values of the workflow state that a run shows: the fields of the `state_schema` of
    the definition version of the run, as plain JSON. They hold references to artifacts and items,
    never copies."""
    fields = definition_of_run(workflow_version).graph.state_schema()["properties"]
    shown = {key: value for key, value in state.items() if key in fields}
    values: dict[str, JsonValue] = json.loads(json.dumps(shown, default=str))
    return values


def run_step_output(row: RunStepRow) -> schemas.RunStep:
    """A step of a run as the list of the steps of the run shows it."""

    usage = read_object(row.usage_json)
    produced = read_list(row.produced_json)
    notes = read_list(row.notes_json)
    return schemas.RunStep(
        id=str(row.id),
        run_id=str(row.run_id),
        sequence=row.sequence,
        node=row.node,
        agent_role=row.agent_role,
        stage=row.stage,
        status=row.status,
        iteration=row.iteration,
        subject_item_id=str(row.subject_item_id) if row.subject_item_id else None,
        model_id=row.model_id,
        llm_calls=row.llm_calls,
        usage=schemas.Usage.model_validate(
            {
                "input_tokens": usage.get("input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
                "cache_read_tokens": usage.get("cache_read_tokens", 0),
                "cache_write_tokens": usage.get("cache_write_tokens", 0),
                "cost_usd": usage.get("cost_usd", 0.0),
                "duration_ms": usage.get("duration_ms", 0),
            }
        ),
        produced=[schemas.ItemRef.model_validate(item) for item in produced],
        notes=[schemas.StepNote.model_validate(note) for note in notes],
        error=row.error,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


async def directive_output(session: AsyncSession, row: DirectiveRow) -> schemas.Directive:
    """A directive with the items it refers to, each as the reference of the item now."""
    entries = read_objects(row.items_json)
    items: list[schemas.DirectiveItem] = []
    for entry in entries:
        item = await item_directory(session).item_live_or_deleted(
            ItemId(UUID(str(entry["item_id"])))
        )
        if item is not None:
            items.append(
                schemas.DirectiveItem(
                    item=schemas.ItemRef(
                        item_id=str(item.id), kind=item.kind, key=item.key, version=item.version
                    ),
                    role=DirectiveItemRole(str(entry["role"])),
                )
            )
    return schemas.Directive(
        id=str(row.id),
        run_id=str(row.run_id),
        kind=row.kind,
        issued_by_step_id=str(row.issued_by_step_id) if row.issued_by_step_id else None,
        human_decision_id=str(row.human_decision_id) if row.human_decision_id else None,
        target_node=row.target_node,
        source=row.source,
        consumed_by_step_id=str(row.consumed_by_step_id) if row.consumed_by_step_id else None,
        iteration=row.iteration,
        instruction=row.instruction,
        items=items,
        details=read_object(row.details_json),
        created_at=row.created_at,
    )


def run_state_output(run: RunRow, step: RunStepRow | None) -> schemas.RunState:
    """The workflow state a step saved; a run without a saved step has no values yet."""
    values = (
        workflow_state_values(read_object(step.state_json), run.workflow_version)
        if step is not None and step.state_json is not None
        else {}
    )
    return schemas.RunState(
        run_id=str(run.id),
        step_id=str(step.id) if step is not None else None,
        workflow_version=run.workflow_version,
        values=values,
    )
