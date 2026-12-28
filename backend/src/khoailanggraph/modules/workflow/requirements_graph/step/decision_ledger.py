"""What the user decided in the project: the answers to the questions of the agents in every run
of it, which every step that may ask, or that writes from the answers, reads, so that no agent
asks the user the same thing twice."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.step.review import answer_words
from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
    asked_questions_of,
    question_answers_of,
)
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import DecisionLedgerEntry
    from khoailanggraph.modules.workflow.application.run_context import RunContext

LEDGER = load_text(GRAPH_PACKAGE, "_decision_ledger", 1)


def ledger_text(entries: Sequence[DecisionLedgerEntry]) -> str:
    """The answers that still hold, under the rules of the ledger; empty when the user answered
    nothing yet."""
    lines = ledger_lines(entries)
    return fill(LEDGER, {"decisions": lines}) if lines else ""


def ledger_lines(entries: Sequence[DecisionLedgerEntry]) -> str:
    """The answers that still hold, one line each with the key of its question, the newest first;
    empty when the user answered nothing yet. A question that the user left counts as answered
    with its default, which they accepted by leaving it."""
    lines: list[str] = []
    for entry in entries:
        if entry["superseded"]:
            continue
        [question] = asked_questions_of([entry["question"]])
        answer = entry["answer"]
        key = entry["question_key"]
        given = (
            question["default_answer"]
            if answer is None
            else question_answers_of({key: answer})[key]
        )
        words = answer_words(question, given)
        if words:
            lines.append(f"- {entry['question_key']}: {question['prompt']} {words}")
    return "\n".join(lines)


def ledger_of(context: RunContext) -> list[DecisionLedgerEntry] | None:
    """The ledger of decisions of the project of the run; None when the run reads none."""
    ledger = context.decision_ledger
    return None if ledger is None else ledger.entries_of_project(context.run_id)
