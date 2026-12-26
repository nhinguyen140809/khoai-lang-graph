"""What a model of the gateway reads when it answers the bounded questions of a decision."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.definition import workflow_definition
from khoailanggraph.shared.agents.chat_messages import SystemMessage, UserMessage
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
        DecisionSpec,
    )
    from khoailanggraph.shared.agents.chat_messages import ChatMessage

DECISION_TASK = load_text(workflow_definition.GRAPH_PACKAGE, "_decision_task", 1)
DECISION_INPUT = load_text(workflow_definition.GRAPH_PACKAGE, "_decision_input", 1)
YES_NO_QUESTION = load_text(workflow_definition.GRAPH_PACKAGE, "_yesno_question", 1)
CHOICE_QUESTION = load_text(workflow_definition.GRAPH_PACKAGE, "_choice_question", 1)


def messages_of(
    context: Mapping[str, object], specs: Sequence[DecisionSpec], max_chars: int
) -> list[ChatMessage]:
    """The task, then the questions with at most `max_chars` characters of the context."""
    questions = "\n".join(map(_question_of, specs))
    values = {"questions": questions, "state": _rendered(context, max_chars)}
    return [SystemMessage(DECISION_TASK), UserMessage(fill(DECISION_INPUT, values))]


def _rendered(context: Mapping[str, object], max_chars: int) -> str:
    """The decision context as bounded JSON for the model."""
    try:
        rendered = json.dumps(context, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(context)[:max_chars]
    return rendered[:max_chars]


def _question_of(spec: DecisionSpec) -> str:
    """A question as the model reads it, on one line."""
    if spec.kind == "noul":  # noqa: PLR2004 - older than the rule
        return fill(YES_NO_QUESTION, {"name": spec.name, "criteria": spec.criteria or spec.name})
    options = [f"{option.get('value')}: {option.get('what', '')}" for option in spec.options or []]
    return fill(CHOICE_QUESTION, {"name": spec.name, "options": ", ".join(options)})
