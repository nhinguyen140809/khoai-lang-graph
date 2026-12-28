"""A summary that a step made is kept with the step, by the scope that the step read it in."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from khoailanggraph.modules.execution.application.walk.step_execution import summaries_made
from khoailanggraph.modules.runs import MemoryScope
from khoailanggraph.modules.workflow import ConversationSummary, StepResult, SummaryScope
from khoailanggraph.shared.agents.memory import MemorySummaryRecord
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
from khoailanggraph.shared.kernel.step_status import StepStatus
from support.run_context import fake_run_context

NOW = datetime(2026, 12, 27, tzinfo=UTC)


def test_each_summary_of_the_step_is_kept_with_the_step_and_its_scope() -> None:
    run_id, first, last = uuid4(), uuid4(), uuid4()
    made = ConversationSummary(
        SummaryScope(MemoryScopeKind.ROLE_RUN, str(run_id), AgentRole("analyst")),
        MemorySummaryRecord(str(first), str(last), "Round 1 wrote REQ-001."),
        "openai:model",
        1,
    )
    result = StepResult(
        StepStatus.SUCCEEDED, {}, fake_run_context().open_changes(), (), (), summaries=(made,)
    )
    step_id, project_id, summary_id = uuid4(), ProjectId(uuid4()), uuid4()

    [kept] = summaries_made([result], step_id, project_id, lambda: summary_id, NOW)

    assert kept.id == summary_id
    assert kept.scope == MemoryScope(
        kind=MemoryScopeKind.ROLE_RUN, scope_id=run_id, agent_role=AgentRole("analyst")
    )
    assert (kept.first_source_id, kept.last_source_id) == (first, last)
    assert (kept.content, kept.model_id, kept.prompt_version) == (
        "Round 1 wrote REQ-001.",
        "openai:model",
        1,
    )
    assert (kept.project_id, kept.created_in_step_id, kept.created_at) == (project_id, step_id, NOW)
