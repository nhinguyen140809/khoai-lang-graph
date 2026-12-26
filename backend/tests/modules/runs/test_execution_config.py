"""The part of the config of a run that its execution reads, with its types and defaults."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from khoailanggraph.modules.runs.domain.execution_config import ExecutionConfig
from khoailanggraph.shared.kernel.run_defaults import DEFAULT_MAX_STEPS


def test_a_config_without_limits_takes_the_defaults() -> None:
    limits = ExecutionConfig.model_validate({})
    assert limits.max_steps == DEFAULT_MAX_STEPS
    assert limits.max_cost_usd is None
    assert limits.models == {}


def test_the_limits_and_the_models_of_a_run_are_read_with_their_types() -> None:
    limits = ExecutionConfig.model_validate(
        {"max_steps": "12", "max_cost_usd": 1.5, "models": {"planner": "fake:demo"}}
    )
    assert limits.max_steps == 12
    assert limits.max_cost_usd == pytest.approx(1.5)
    assert limits.models == {"planner": "fake:demo"}


def test_the_parts_that_a_workflow_reads_are_left_to_it() -> None:
    limits = ExecutionConfig.model_validate(
        {"parameters": {"max_turns": 3}, "output_language": "en"}
    )
    assert "parameters" not in limits.model_dump()


@pytest.mark.parametrize("steps", [0, -1])
def test_a_run_without_a_step_is_refused(steps: int) -> None:
    with pytest.raises(ValidationError):
        ExecutionConfig.model_validate({"max_steps": steps})
