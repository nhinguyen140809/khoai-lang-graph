"""The methods that the harness can run, under one signature. A new method is one entry here."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, Any, Protocol

from khoailanggraph.domain.run_config import RunParameters

from .baselines import METHODS as BASELINES
from .baselines import run_baseline
from .runner import run_khoailanggraph

if TYPE_CHECKING:
    from .scenarios import Scenario


class Method(Protocol):
    def __call__(
        self,
        scenario: Scenario,
        *,
        model: str,
        parameters: dict[str, int],
        max_cost_usd: float | None,
    ) -> dict[str, Any]: ...


def _workflow(
    scenario: Scenario,
    *,
    model: str,
    parameters: dict[str, int],
    max_cost_usd: float | None,
    grounded: bool,
) -> dict[str, Any]:
    return run_khoailanggraph(
        scenario,
        model=model,
        parameters=RunParameters(**parameters).model_dump(),
        max_cost_usd=max_cost_usd,
        grounded=grounded,
    )


def _baseline(
    scenario: Scenario,
    *,
    model: str,
    parameters: dict[str, int],
    max_cost_usd: float | None,
    name: str,
) -> dict[str, Any]:
    if parameters:
        msg = f"{name} takes no parameters of the workflow"
        raise ValueError(msg)
    return run_baseline(name, scenario, model=model, max_cost_usd=max_cost_usd)


METHODS: dict[str, Method] = {
    "khoailanggraph": partial(_workflow, grounded=True),
    "without_grounding": partial(_workflow, grounded=False),
    **{name: partial(_baseline, name=name) for name in BASELINES},
}
