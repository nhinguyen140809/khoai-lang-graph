#!/usr/bin/env python
"""Send the requests of `evals/routing_requests.json` to the intent router and say how many it
routes right, so that a change of its prompt or of what it reads can be compared.

    uv run python scripts/measure_routing.py               # each request once
    uv run python scripts/measure_routing.py --trials 3    # each request three times

It calls the model of the intent router once for each request and trial, and runs no workflow. An
answer is right when both hold:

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
from khoailanggraph.modules.workflow import ThreadMessages
from khoailanggraph.modules.workflow.requirements_graph.context.project_holdings import (
    ProjectHoldings,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.intent_router import ask_router
from khoailanggraph.shared.kernel.agent_role import AgentRole

if TYPE_CHECKING:
    from collections.abc import Sequence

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


def choose(router: ModelClient, request: Request, project: ProjectHoldings) -> Choice:
    """The choice of the router. A call that fails counts as a wrong answer, so that the answers
    of the other calls are not lost."""
    try:
        answer = ask_router(
            router,
            project,
            messages="\n".join(
                f"{index}. {message}" for index, message in enumerate(request.messages, start=1)
            ),
            thread=ThreadMessages(history=request.history),
            output_language=OUTPUT_LANGUAGE,
            # A request is measured on its own, before the user decided anything in its project.
            decisions="",
        )
    except Exception as error:  # noqa: BLE001 - the report shows it
        return Choice(f"{FAILED} ({type(error).__name__})")
    return Choice(ASK if answer.questions else answer.target_node, tuple(answer.about))


def measure(router: ModelClient, trials: int) -> list[tuple[Request, list[Choice]]]:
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
    settings = get_settings().llm
    clients = model_clients(load_registry(settings), settings)
    report(measure(clients.of_role(AgentRole("intent_router")), trials))


if __name__ == "__main__":
    main()
