"""One recorded run: a method on a scenario, written to `results/` of an experiment."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from khoailanggraph.domain.run_config import RunParameters

from .baselines import METHODS, run_baseline
from .runner import run_khoailanggraph

if TYPE_CHECKING:
    from pathlib import Path

    from .scenarios import Scenario

WORKFLOW = "khoailanggraph"
WITHOUT_GROUNDING = "without_grounding"
ALL_METHODS = [WORKFLOW, WITHOUT_GROUNDING, *METHODS]


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def result_path(out: Path, name: str, scenario: str, repeat: int) -> Path:
    return out / "results" / f"{name}-{scenario}-r{repeat}.json"


def record_run(
    out: Path,
    scenario: Scenario,
    *,
    method: str,
    name: str,
    repeat: int,
    model: str,
    max_cost_usd: float | None,
    parameters: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Run once and write the record. `name` is what the results call the method: a variant
    that changes a parameter has its own name."""
    target = result_path(out, name, scenario.id, repeat)
    if target.exists():
        msg = f"{target} is already recorded"
        raise FileExistsError(msg)
    started_at = datetime.now(UTC).isoformat()
    if method in (WORKFLOW, WITHOUT_GROUNDING):
        record = run_khoailanggraph(
            scenario,
            model=model,
            parameters=RunParameters(**(parameters or {})).model_dump(),
            max_cost_usd=max_cost_usd,
            grounded=method == WORKFLOW,
        )
    else:
        record = run_baseline(method, scenario, model=model, max_cost_usd=max_cost_usd)
    record = {
        "method": name,
        "scenario": scenario.id,
        "repeat": repeat,
        "git_sha": _git("rev-parse", "--short", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
        "started_at": started_at,
        **record,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, ensure_ascii=False, indent=1, default=str), "utf-8")
    return record
