"""What the user is asked at a checkpoint, made from the review that the node before it wrote.

The definition gives a checkpoint a fixed prompt, fixed options and, when `agent_questions` is set,
room for questions of the agent. The node before the checkpoint knows what it just found, so it
writes a `ReviewOutput`: a prompt that fits this case, suggested answers for the options that ask
for feedback, and a few questions with a default each. `checkpoint_review` turns it into the
payload of the interrupt, dropping whatever does not hold the rules of a question, and
`describe_answers` turns the answers back into words for the agents that continue the run, and
`answered_outcome` records them as the outcome of the checkpoint.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, NotRequired, TypedDict

from khoailanggraph.modules.workflow.domain.question_source import QuestionSource
from khoailanggraph.modules.workflow.domain.question_type import QuestionType
from khoailanggraph.modules.workflow.requirements_engineering import (
    definition as workflow_definition,
)
from khoailanggraph.modules.workflow.requirements_engineering.definition_entries import (
    CheckpointOption,
    CheckpointQuestion,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.domain.node_id import NodeId
    from khoailanggraph.modules.workflow.requirements_engineering.definition_entries import (
        NodeDefinition,
        QuestionAnswer,
        QuestionChoice,
    )
    from khoailanggraph.modules.workflow.requirements_engineering.state import (
        CheckpointOutcome,
        ReviewBrief,
    )

_RULES = workflow_definition.latest_definition().graph.question_rules()
MAX_QUESTIONS = _RULES["max_questions"]
MIN_CHOICES = _RULES["min_choices"]
MAX_CHOICES = _RULES["max_choices"]
PROMPT_LENGTH = 300
LABEL_LENGTH = 40
DESCRIPTION_LENGTH = 120
QUESTION_LENGTH = 140
CHOICE_LENGTH = 60
FEEDBACK_LENGTH = 300

_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
OTHER_KEY = "other"
OTHER_OPTION_KEY = "other"
OTHER_LABEL = "Something else, please tell me"


class ReviewOption(CheckpointOption):
    """An option of a checkpoint as the user sees it, with the description and the suggested
    feedback that the review of this case gives it."""

    description: NotRequired[str]
    suggested_feedback: NotRequired[str]


class AskedQuestion(CheckpointQuestion):
    """A question that the user is asked at a checkpoint, and whether the definition or the agent
    asks it."""

    source: NotRequired[QuestionSource]


class CheckpointReview(TypedDict):
    """What the user is asked at a checkpoint: the prompt, the options and the questions."""

    prompt: str
    options: list[ReviewOption]
    questions: list[AskedQuestion]


def _review_option(option: CheckpointOption) -> ReviewOption:
    """A copy of an option of the definition, to which the review of this case adds its words."""
    return {
        "key": option["key"],
        "label": option["label"],
        "requires_feedback": option["requires_feedback"],
        "approves": option["approves"],
        "is_default": option["is_default"],
    }


def _asked_question(question: CheckpointQuestion) -> AskedQuestion:
    """A copy of a question of the definition, as the user is asked it."""
    return {
        "key": question["key"],
        "type": question["type"],
        "prompt": question["prompt"],
        "required": question["required"],
        "choices": question["choices"],
        "min_selected": question["min_selected"],
        "max_selected": question["max_selected"],
        "default_answer": question["default_answer"],
    }


def _listed(value: object) -> list[object]:
    """A list that the model wrote, or nothing when it wrote something else."""
    return value if isinstance(value, list) else []


def _text(value: object, limit: int) -> str:
    """A text of the model, trimmed and cut at `limit` characters."""
    return str(value or "").strip()[:limit].strip()


def checkpoint_review(spec: NodeDefinition, brief: ReviewBrief | None) -> CheckpointReview:
    """The prompt, the options and the questions of a checkpoint for this case.

    Without a brief, or for what the brief leaves out, the definition's own words stand. Questions
    of the agent come only when the checkpoint allows them (`agent_questions`)."""
    brief = brief or {}
    prompt = _text(brief.get("prompt"), PROMPT_LENGTH) or spec.get("prompt", "")
    suggestions = {
        str(entry.get("key")): entry
        for entry in _listed(brief.get("options"))
        if isinstance(entry, dict)
    }
    options: list[ReviewOption] = []
    for option in spec.get("options", []):
        merged = _review_option(option)
        suggestion = suggestions.get(option["key"], {})
        label = _text(suggestion.get("label"), LABEL_LENGTH)
        if label:
            merged["label"] = label
        description = _text(suggestion.get("description"), DESCRIPTION_LENGTH)
        if description:
            merged["description"] = description
        feedback = _text(suggestion.get("suggested_feedback"), FEEDBACK_LENGTH)
        if feedback and option["requires_feedback"] and option["key"] != OTHER_OPTION_KEY:
            merged["suggested_feedback"] = feedback
        options.append(merged)
    questions = [_asked_question(question) for question in spec.get("questions", [])]
    if spec.get("agent_questions"):
        taken = {question["key"] for question in questions}
        asked = 0
        for raw in _listed(brief.get("questions")):
            question = agent_question(raw, taken)
            if question is None:
                continue
            taken.add(question["key"])
            questions.append(question)
            asked += 1
            if asked == MAX_QUESTIONS:
                break
    return {"prompt": prompt, "options": options, "questions": questions}


def agent_question(raw: object, taken: set[str]) -> AskedQuestion | None:  # noqa: PLR0911 - older than the rule
    """A question of the agent as the interrupt carries it, or None when it breaks a rule."""
    if not isinstance(raw, dict):
        return None
    key = str(raw.get("key") or "")
    prompt = _text(raw.get("prompt"), QUESTION_LENGTH)
    kind = raw.get("kind")
    if not _KEY.match(key) or key in taken or not prompt:
        return None
    if kind == QuestionType.FREE_TEXT:
        return {
            "key": key,
            "type": QuestionType.FREE_TEXT,
            "prompt": prompt,
            "required": False,
            "choices": [],
            "min_selected": None,
            "max_selected": None,
            "default_answer": None,
            "source": QuestionSource.AGENT,
        }
    if kind not in {QuestionType.SINGLE_SELECT, QuestionType.MULTI_SELECT}:
        return None
    question_type = QuestionType(kind)
    choices = _choices(raw.get("choices"))
    if len(choices) < MIN_CHOICES:
        return None
    keys = [choice["key"] for choice in choices]
    wanted = [str(key) for key in raw.get("default_choice_keys") or [] if str(key) in keys]
    default = wanted[:1] if question_type is QuestionType.SINGLE_SELECT else wanted
    if not default:
        default = keys[:1]
    # The user may always say something the choices do not.
    choices.append({"key": OTHER_KEY, "label": OTHER_LABEL, "requires_text": True})
    return {
        "key": key,
        "type": question_type,
        "prompt": prompt,
        # Leaving it alone accepts the default, so the review can be approved without a word.
        "required": False,
        "choices": choices,
        "min_selected": 1 if question_type is QuestionType.MULTI_SELECT else None,
        "max_selected": None,
        "default_answer": {"choice_keys": default, "text": None, "number": None},
        "source": QuestionSource.AGENT,
    }


def _choices(raw: object) -> list[QuestionChoice]:
    """The choices of a question that are valid, each key once, at most four."""
    choices: list[QuestionChoice] = []
    seen: set[str] = {OTHER_KEY}
    for entry in _listed(raw):
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key") or "")
        label = _text(entry.get("label"), CHOICE_LENGTH)
        if not _KEY.match(key) or key in seen or not label:
            continue
        seen.add(key)
        choice: QuestionChoice = {"key": key, "label": label, "requires_text": False}
        description = _text(entry.get("description"), DESCRIPTION_LENGTH)
        if description:
            choice["description"] = description
        choices.append(choice)
    return choices[:MAX_CHOICES]


def describe_answers(
    questions: Sequence[AskedQuestion], answers: Mapping[str, QuestionAnswer]
) -> str:
    """The answers to the questions of the agent as lines of words, for the agents that go on.

    A question that was not answered counts as answered with its default, which the user accepted
    by leaving it. Questions of the definition are left out: the option and the feedback carry
    them."""
    lines: list[str] = []
    for question in questions:
        if question.get("source") != "agent":  # noqa: PLR2004 - older than the rule
            continue
        answer = answers.get(question["key"]) or question["default_answer"]
        text = _answer_words(question, answer)
        if text:
            lines.append(f"- {question['prompt']} {text}")
    if not lines:
        return ""
    return "What the user decided at the review:\n" + "\n".join(lines)


def answered_outcome(
    node: NodeId,
    option: str,
    feedback: str | None,
    questions: Sequence[AskedQuestion],
    answers: Mapping[str, QuestionAnswer],
) -> CheckpointOutcome:
    """The outcome that a checkpoint records once the user answered it: the option, and the words
    of the user followed by the answers as lines."""
    decided = describe_answers(questions, answers)
    return {
        "node": node,
        "option": option,
        "feedback": "\n\n".join(part for part in (feedback or "", decided) if part),
        "automatic": False,
    }


def unasked_outcome(node: NodeId) -> CheckpointOutcome:
    """The outcome of a checkpoint that had nothing to ask: its default option, or none for a
    checkpoint that only asks, taken at once."""
    options = workflow_definition.latest_definition().graph.nodes()[node].get("options", [])
    default = next((option for option in options if option["is_default"]), None)
    return {
        "node": node,
        "option": "" if default is None else default["key"],
        "feedback": "",
        "automatic": True,
        "silent": True,
    }


def _answer_words(question: CheckpointQuestion, answer: QuestionAnswer | None) -> str:
    if answer is None:
        return ""
    labels = {choice["key"]: choice["label"] for choice in question["choices"]}
    chosen = [labels.get(key, key) for key in answer.get("choice_keys") or []]
    text = (answer.get("text") or "").strip()
    parts = [", ".join(chosen)] if chosen else []
    if text:
        parts.append(text if not chosen else f"({text})")
    return " ".join(parts)
