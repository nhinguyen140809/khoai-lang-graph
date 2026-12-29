"""Checks the data files against the product, without running anything: a step, a checkpoint or a
setting that does not exist would otherwise show only in the middle of a paid run."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from dotenv import dotenv_values

from khoailanggraph.composition.settings import concerns
from khoailanggraph.modules.workflow import RunParameters, latest_definition
from khoailanggraph.shared.settings.config_file import paths_of
from khoailanggraph_evals.cases import ItemsExpectation, select_cases
from khoailanggraph_evals.compare import Thresholds
from khoailanggraph_evals.experiment import CONFIG_FILE, load_experiment
from khoailanggraph_evals.metrics import BY_NAME
from khoailanggraph_evals.model import load_yaml
from khoailanggraph_evals.paths import BACKEND

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from pathlib import Path

    from khoailanggraph_evals.cases import Case, Decision
    from khoailanggraph_evals.experiment import Experiment


def behavior_settings() -> set[str]:
    """The environment variables that override a value of `config/app.yaml`."""
    return {name.upper() for concern in concerns().values() for name in paths_of(concern)}


def local_overrides(experiment: Experiment) -> list[str]:
    """The settings of behavior that this machine overrides and the experiment does not name. They
    would make the same experiment give other results on another machine."""
    variants = [experiment.variant(name) for name in experiment.variants]
    named = {name for variant in variants for name in variant.settings}
    set_here = {name.upper() for name in (*dotenv_values(BACKEND / ".env"), *os.environ)}  # noqa: TID251 - only the names
    return sorted((behavior_settings() & set_here) - named)


def _unknown(what: str, names: Iterable[str], known: Iterable[str]) -> list[str]:
    allowed = set(known)
    return [f"no {what} is named {name!r}" for name in names if name not in allowed]


def _decision_problems(decision: Decision) -> list[str]:
    definition = latest_definition()
    if decision.checkpoint not in definition.pause_points():
        return [f"the run never stops at a node named {decision.checkpoint!r}"]
    node = definition.graph.nodes()[decision.checkpoint]
    options = {option["key"]: option for option in node.get("options", [])}
    if decision.option is None:
        return []
    if decision.option not in options:
        return [f"{decision.checkpoint} has no option {decision.option!r}"]
    if options[decision.option]["requires_feedback"] and not decision.feedback:
        return [f"{decision.checkpoint}: the option {decision.option!r} needs a feedback"]
    return []


def case_problems(case: Case) -> list[str]:
    """What a case names that the workflow does not have."""
    problems = [problem for decision in case.decisions for problem in _decision_problems(decision)]
    for expectation in case.expect:
        if isinstance(expectation, ItemsExpectation):
            problems += _unknown(
                "kind of item", expectation.items, latest_definition().documents.item_kinds()
            )
        else:
            problems += _unknown("step", [expectation.steps], latest_definition().graph.nodes())
            if expectation.run is not None and expectation.run > 1 + len(case.messages):
                problems.append(f"{expectation.name}: the case has no run {expectation.run}")
    return [f"case {case.id}: {problem}" for problem in problems]


def experiment_problems(experiment: Experiment, cases: Mapping[str, Case]) -> list[str]:
    """What an experiment names that the cases or the product do not have."""
    try:
        select_cases(dict(cases), experiment.cases)
    except ValueError as error:
        problems = [str(error)]
    else:
        problems = []
    for name in experiment.variants:
        variant = experiment.variant(name)
        problems += _unknown("agent role", variant.models, latest_definition().roles.agent_roles())
        problems += _unknown("run parameter", variant.parameters, RunParameters.model_fields)
        problems += _unknown("setting of config/app.yaml", variant.settings, behavior_settings())
    return problems


def threshold_problems(thresholds: Path) -> list[str]:
    """What the thresholds name that is not a metric."""
    content = load_yaml(Thresholds, thresholds)
    return _unknown("metric", [*content.min_change, *content.allowed_increase], BY_NAME)


def all_problems(cases: Mapping[str, Case], experiments: Path, thresholds: Path) -> list[str]:
    """The problems of every data file."""
    problems = [problem for case in cases.values() for problem in case_problems(case)]
    for config in sorted(experiments.glob(f"*/{CONFIG_FILE}")):
        found = experiment_problems(load_experiment(config.parent), cases)
        problems += [f"experiment {config.parent.name}: {problem}" for problem in found]
    return problems + threshold_problems(thresholds)
