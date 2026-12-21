"""Small cases, projects and scores for the tests."""

from __future__ import annotations

from typing import Any

from khoailanggraph_evals.cases import Case
from khoailanggraph_evals.metrics import RunData
from khoailanggraph_evals.records import CodeVersion, Job, Record
from khoailanggraph_evals.scores import RunScore

CODE = CodeVersion(commit="abc", tree="def", is_dirty=False)
EXPECT_A_LIMIT = {"name": "limit", "items": ["spec_requirement"], "matching": ["two hours"]}


def case(**changes: Any) -> Case:
    fields = {
        "id": "rooms",
        "title": "Rooms",
        "sets": ["dev"],
        "purpose": "A test.",
        "idea": "Book rooms.",
        "expect": [EXPECT_A_LIMIT],
        **changes,
    }
    return Case.model_validate(fields)


def job(of: Case | None = None, **changes: Any) -> Job:
    fields: dict[str, Any] = {
        "variant_name": "baseline",
        "variant": {},
        "case": of or case(),
        "repeat": 1,
        "max_steps": 10,
        "max_run_cost_usd": 1,
        "code": CODE,
        **changes,
    }
    return Job.model_validate(fields)


def record(of: Job | None = None, **changes: Any) -> Record:
    fields: dict[str, Any] = {
        "job": of or job(),
        "status": "succeeded",
        "error": None,
        "cost_usd": 0.5,
        "duration_s": 60,
        "started_at": "2026-12-21T10:00:00+00:00",
        "reviews": [],
        **changes,
    }
    return Record.model_validate(fields)


def item(
    item_id: str, kind: str, *, review_status: str = "draft", position: int = 0, **content: Any
) -> dict[str, Any]:
    return {
        "id": item_id,
        "kind": kind,
        "artifact_id": "a1",
        "position": position,
        "review_status": review_status,
        "content": content,
    }


def link(source: str, link_type: str, target: str) -> dict[str, Any]:
    return {"source_item_id": source, "link_type": link_type, "target_item_id": target}


def project(
    *items: dict[str, Any],
    links: tuple[dict[str, Any], ...] = (),
    steps: tuple[tuple[str, ...], ...] = ((),),
) -> dict[str, Any]:
    """A project with one run for each entry of `steps`."""
    runs = [f"run{number}" for number in range(len(steps))]
    return {
        "runs": [{"id": run} for run in runs],
        "steps": {
            run: [{"node": node} for node in nodes] for run, nodes in zip(runs, steps, strict=True)
        },
        "items": list(items),
        "links": list(links),
    }


def span(operation: str, *, status: str = "UNSET", events: tuple[str, ...] = (), **attributes: Any):
    return {
        "attributes": {"gen_ai.operation.name": operation, **attributes},
        "status": {"status_code": status},
        "events": [{"name": name} for name in events],
    }


def run_data(content: dict[str, Any], *spans: dict[str, Any], **changes: Any) -> RunData:
    done = record(**changes)
    return RunData(case=done.job.case, record=done, project=content, spans=spans)


def score(of: str, repeat: int, **metrics: float | None) -> RunScore:
    return RunScore(
        variant="baseline",
        case=of,
        repeat=repeat,
        input_digest=of,
        expect_digest=of,
        error_code=None,
        missed=(),
        metrics=metrics,
    )
