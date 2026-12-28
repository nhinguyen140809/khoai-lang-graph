#!/usr/bin/env python
"""Send the requests of `evals/routing_requests.json` to the intent router and say how many it
routes right, so that a change of its prompt or of what it reads can be compared.

    uv run python scripts/measure_routing.py               # each request once
    uv run python scripts/measure_routing.py --trials 3    # each request three times

It runs the short tool loop of the intent router for each request and trial, as a run does, and
runs no workflow. The user decided nothing yet in the project of a request, and a call of
`ask_user` ends the loop: the router asked. An answer is right when both hold:

- the step is one of `expected`; `ask` means that the router is to ask the user first;
- the items it names are all of `about`, and no others than those of `may_name`. A request without
  `about` says nothing about the items.
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.model_access.adapters import load_registry, model_clients
from khoailanggraph.modules.workflow import RunParameters, ThreadMessages, UserDecisions
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles
from khoailanggraph.modules.workflow.requirements_graph.context.project_holdings import (
    ProjectHoldings,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.intent_router import (
    ROUTE_WITH_TOOLS_TASK,
    router_loop,
    router_sections,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.router_targets import (
    router_targets,
    target_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.decision_tools import UserAsks
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopRun,
    run_role_loop,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.tool_registry import StepTools
from khoailanggraph.shared.agents.context import EMPTY_INPUT

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow import DecisionRequest, UserDecision
    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.shared.agents.model_client import ModelClient

REQUESTS = Path(__file__).parent.parent / "evals" / "routing_requests.json"
MODEL_WORKERS = 4
ASK = "ask"
FAILED = "failed"
OUTPUT_LANGUAGE = "English"


@dataclass(frozen=True)
class Request:
    """One entry of the file, with the answer that it should get."""

    key: str
    project: str
    messages: Sequence[str]
    expected: Sequence[str]
    history: Sequence[str] = ()
    about: Sequence[str] | None = None
    may_name: Sequence[str] = ()


@dataclass(frozen=True)
class Choice:
    """What the router chose: the step, or `ask` when it asks first, and the items it named."""

    step: str
    about: tuple[str, ...] = ()


def read_requests() -> tuple[dict[str, ProjectHoldings], list[Request]]:
    data = json.loads(REQUESTS.read_text(encoding="utf-8"))
    projects = {key: ProjectHoldings(**held) for key, held in data["projects"].items()}
    return projects, [Request(**entry) for entry in data["requests"]]


def step_is_right(request: Request, choice: Choice) -> bool:
    return choice.step in request.expected


def items_are_right(request: Request, choice: Choice) -> bool:
    """Whether the named items are the ones of the request; a question names none yet."""
    if request.about is None or choice.step == ASK:
        return True
    needed, named = set(request.about), set(choice.about)
    return needed <= named <= needed | set(request.may_name)


class RouterAskedError(Exception):
    """The router asked the user, which ends the measured loop."""


class _AskEndsTheLoop(UserDecisions):
    """The user of a measured request, who never answers: the question is what was measured."""

    def decision_on(self, request: DecisionRequest) -> UserDecision:  # noqa: PLR6301 - the shape of the port
        raise RouterAskedError(request)


@dataclass(frozen=True)
class Router:
    """The model of the router, and the limits of its agents in the settings of the app."""

    client: ModelClient
    settings: AgentSettings


def choose(router: Router, request: Request, project: ProjectHoldings) -> Choice:
    """The choice of the router. A call that fails counts as a wrong answer, so that the answers
    of the other calls are not lost."""
    messages = "\n".join(
        f"{index}. {message}" for index, message in enumerate(request.messages, start=1)
    )
    definition = latest_definition()
    sections = router_sections(
        project, messages, ThreadMessages(history=request.history), OUTPUT_LANGUAGE
    )
    submission = router_loop(definition).submission
    # A request is measured on its own, before the user decided anything in its project.
    asks = UserAsks(request.key, node_ids.INTENT_ROUTER, True, None, _AskEndsTheLoop())  # noqa: FBT003 - the run stops for the user
    step_tools = StepTools(None, router.settings, submission=submission, asks=asks)
    loop_run = LoopRun(router.client, step_tools, submission, RunParameters())
    try:
        answer = run_role_loop(
            agent_roles.INTENT_ROUTER,
            definition,
            loop_run,
            # No step of a run came before a request that is measured on its own.
            {
                **sections,
                "targets": target_lines(router_targets(definition)),
                "steps": EMPTY_INPUT,
                "task": ROUTE_WITH_TOOLS_TASK,
            },
        )
    except RouterAskedError:
        return Choice(ASK)
    except Exception as error:  # noqa: BLE001 - the report shows it
        return Choice(f"{FAILED} ({type(error).__name__})")
    return Choice(answer.target_node, tuple(answer.about))


def measure(router: Router, trials: int) -> list[tuple[Request, list[Choice]]]:
    projects, requests = read_requests()
    asked = [request for request in requests for _ in range(trials)]
    with ThreadPoolExecutor(MODEL_WORKERS) as pool:
        choices = list(
            pool.map(lambda request: choose(router, request, projects[request.project]), asked)
        )
    return [
        (request, choices[index * trials : (index + 1) * trials])
        for index, request in enumerate(requests)
    ]


def report(results: list[tuple[Request, list[Choice]]]) -> None:
    """One line for each request, and under it each wrong answer."""
    row = "{:<26}{:>7}{:>7}  {}"
    print(row.format("request", "step", "items", "expected"))
    total = right_steps = right_items = 0
    for request, choices in results:
        steps = [step_is_right(request, choice) for choice in choices]
        items = [items_are_right(request, choice) for choice in choices]
        total += len(choices)
        right_steps += sum(steps)
        right_items += sum(items)
        expected = " ".join([" or ".join(request.expected), *(request.about or ())])
        counts = f"{sum(steps)}/{len(choices)}", f"{sum(items)}/{len(choices)}"
        print(row.format(request.key, *counts, expected))
        for choice, *is_right in zip(choices, steps, items, strict=True):
            if not all(is_right):
                print(f"    chose {' '.join([choice.step, *choice.about])}")
    print(row.format("all", f"{right_steps}/{total}", f"{right_items}/{total}", ""))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--trials", type=int, default=1, help="how often each request is sent")
    trials = parser.parse_args().trials
    settings = get_settings()
    clients = model_clients(load_registry(settings.llm), settings.llm)
    router = Router(clients.of_role(agent_roles.INTENT_ROUTER), settings.agents)
    report(measure(router, trials))


if __name__ == "__main__":
    main()
