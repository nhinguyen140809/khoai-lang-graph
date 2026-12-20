"""One run of KhoaiLangGraph on one scenario, with every review answered automatically."""

from __future__ import annotations

import time
from typing import Any

from khoailanggraph.agents.requirements_engineering import definition
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.ports import RunLimitError
from khoailanggraph.agents.requirements_engineering.state import make_initial_state
from khoailanggraph.llm.factory import reset_model_cache
from khoailanggraph.llm.registry import default_registry
from khoailanggraph.llm.usage import Usage, add_usage, zero_usage
from khoailanggraph.settings import get_settings
from khoailanggraph.tools.research import make_research_search

from .artifact_store import InMemoryArtifactSink, InMemoryDirectiveSink
from .scenarios import Scenario

MAX_STEPS = 200


class UsageMeter:
    """Counts what each agent role used and stops a run at its cost limit."""

    def __init__(self, max_cost_usd: float | None) -> None:
        self.max_cost_usd = max_cost_usd
        self.total = zero_usage()
        self.roles: dict[str, Usage] = {}
        self.calls: dict[str, int] = {}

    def before_call(self, role: str) -> None:
        if self.max_cost_usd is not None and self.total["cost_usd"] >= self.max_cost_usd:
            msg = f"The run reached its cost limit of {self.max_cost_usd} US dollars."
            raise RunLimitError("cost_limit_exceeded", msg)

    def record_text(self, role: str, text: str) -> None:
        pass

    def record_call(self, role: str, model_id: str, usage: Usage) -> None:
        self.total = add_usage(self.total, usage)
        self.roles[role] = add_usage(self.roles.get(role, zero_usage()), usage)
        self.calls[role] = self.calls.get(role, 0) + 1

    def record(self) -> dict[str, Any]:
        return {"usage": self.total, "usage_by_role": self.roles, "calls_by_role": self.calls}


def agent_roles() -> list[str]:
    return list(definition.agent_roles())


def run_khoailanggraph(
    scenario: Scenario,
    *,
    model: str,
    parameters: dict[str, int],
    max_cost_usd: float | None,
    grounded: bool = True,
) -> dict[str, Any]:
    """The record of one run: status, usage, the steps walked and every artifact written."""
    reset_model_cache()
    sink, directives = InMemoryArtifactSink(), InMemoryDirectiveSink()
    meter = UsageMeter(max_cost_usd)
    models = dict.fromkeys(agent_roles(), model)
    run_config = {
        "models": models,
        "review_checkpoints": [],
        "output_language": "en",
        "max_steps": MAX_STEPS,
        "max_cost_usd": max_cost_usd,
        "parameters": parameters,
    }
    run_id = f"eval-{scenario.id}"
    state = make_initial_state(scenario.id, scenario.brief, run_config, first_run=True)
    config = {
        "recursion_limit": MAX_STEPS,
        "configurable": {
            "run_id": run_id,
            "artifact_sink": sink,
            "directive_sink": directives,
            "llm_gate": meter,
            "models": models,
            "pending_messages": [{"id": f"{run_id}-m1", "content": scenario.brief}],
            "message_history": [],
            "research_search": make_research_search(get_settings()),
            "project_documents": lambda project_id: [],
        },
    }
    nodes: list[str] = []
    final: dict[str, Any] = {}
    error: str | None = None
    started = time.monotonic()
    try:
        for mode, payload in build_re_graph(grounded=grounded).stream(
            state, stream_mode=["updates", "values"], config=config
        ):
            if mode == "values":
                final = payload
                continue
            for node in payload:
                nodes.append(node)
                print(f"  [{time.monotonic() - started:6.0f}s] {node}", flush=True)
    except Exception as exc:  # a failed run is a result of the evaluation
        error = f"{type(exc).__name__}: {exc}"
    failed = error is not None or final.get("status") == "failed"
    return {
        "status": "failed" if failed else "succeeded",
        "error": error or (final.get("error") if failed else None),
        "duration_ms": int((time.monotonic() - started) * 1000),
        "temperature": default_registry().default_temperature,
        "model": model,
        "parameters": parameters,
        "iteration_count": final.get("iteration_count", 0),
        "nodes": nodes,
        **meter.record(),
        "artifacts": sink.artifacts,
        "items": sink.items,
        "links": sink.links,
    }
