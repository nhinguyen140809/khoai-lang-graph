"""The metrics of one run, computed by code from the project and the spans that it left.

A metric is one entry of `METRICS`. `None` means that the run has nothing to measure, and such a run
is left out of the mean of that metric."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from khoailanggraph_evals import spans as trace
from khoailanggraph_evals.expectations import current_items, missed

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from khoailanggraph_evals.cases import Case
    from khoailanggraph_evals.records import Record

# Two questions whose words are this alike, from 0 to 1, count as the same question.
SAME_QUESTION_RATIO = 0.8
INTERVIEWER = "interviewer"
OPEN = "open"
DERIVED_FROM = "derived_from"


@dataclass(frozen=True)
class RunData:
    """A run that has ended, with what it left."""

    case: Case
    record: Record
    project: Mapping[str, Any]
    spans: Sequence[trace.Span]


class Role(StrEnum):
    """How a comparison reads a metric."""

    HIGHER_IS_BETTER = "higher is better"
    LOWER_IS_BETTER = "lower is better"
    # What the run used: it may grow by the part that the thresholds allow.
    RESOURCE = "resource"
    # Says what happened; more is neither better nor worse.
    INFORMATION = "information"


@dataclass(frozen=True)
class Metric:
    """One number of a run."""

    name: str
    role: Role
    meaning: str
    of: Callable[[RunData], float | None]


def ratio(part: float, whole: float) -> float | None:
    """A part of a whole from 0 to 1, or None when there is no whole."""
    return part / whole if whole else None


def _linked_ratio(
    data: RunData, kind: str, link_type: str, *, is_target: bool = False
) -> float | None:
    """The ratio of the items of a kind that are the source, or the target, of such a link."""
    ids = {item["id"] for item in current_items(data.project, kind)}
    end = "target_item_id" if is_target else "source_item_id"
    linked = {link[end] for link in data.project["links"] if link["link_type"] == link_type}
    return ratio(len(ids & linked), len(ids))


def _requirements_in_backlog(data: RunData) -> float | None:
    requirements = {item["id"] for item in current_items(data.project, "spec_requirement")}
    stories = {item["id"] for item in current_items(data.project, "backlog_item")}
    covered = {
        link["target_item_id"]
        for link in data.project["links"]
        if link["link_type"] == DERIVED_FROM and link["source_item_id"] in stories
    }
    return ratio(len(requirements & covered), len(requirements))


def _repeated_questions(data: RunData) -> float | None:
    """The ratio of the questions of the interviewer that repeat an earlier one to the same
    interviewee."""
    interviews: dict[str, list[str]] = {}
    for item in current_items(data.project, "interview_message"):
        if item["content"]["speaker"] == INTERVIEWER:
            interviews.setdefault(item["artifact_id"], []).append(item["content"]["content"])
    questions = [
        (asked[:at], words) for asked in interviews.values() for at, words in enumerate(asked)
    ]
    repeated = sum(
        any(
            SequenceMatcher(None, words, old, autojunk=False).ratio() >= SAME_QUESTION_RATIO
            for old in earlier
        )
        for earlier, words in questions
    )
    return ratio(repeated, len(questions))


def _open_problems(data: RunData) -> int:
    kinds = ("validation_issue", "conflict", "ambiguity_issue")
    return len([i for i in current_items(data.project, *kinds) if i["content"]["status"] == OPEN])


def _expectations_met(data: RunData) -> float | None:
    wanted = len(data.case.expect)
    return ratio(wanted - len(missed(data.case, data.project)), wanted)


def _count_of(kind: str) -> Callable[[RunData], float]:
    return lambda data: len(current_items(data.project, kind))


def _steps(data: RunData) -> float:
    return sum(len(steps) for steps in data.project["steps"].values())


def _tokens(attribute: str) -> Callable[[RunData], float]:
    return lambda data: trace.total(trace.model_calls(data.spans), attribute)


def _cache_read_ratio(data: RunData) -> float | None:
    calls = trace.model_calls(data.spans)
    return ratio(
        trace.total(calls, trace.CACHE_READ_TOKENS), trace.total(calls, trace.INPUT_TOKENS)
    )


def _failed_ratio(
    calls_of: Callable[[Sequence[trace.Span]], list[trace.Span]],
) -> Callable[[RunData], float | None]:
    def of(data: RunData) -> float | None:
        calls = calls_of(data.spans)
        return ratio(len(trace.failed(calls)), len(calls))

    return of


_UP, _DOWN = Role.HIGHER_IS_BETTER, Role.LOWER_IS_BETTER
_USE, _INFO = Role.RESOURCE, Role.INFORMATION

METRICS = (
    Metric(
        "succeeded",
        _UP,
        "1 when every run of the case succeeded, else 0",
        lambda data: float(data.record.error is None),
    ),
    Metric(
        "expectations_met",
        _UP,
        "ratio of the expectations of the case that hold",
        _expectations_met,
    ),
    Metric(
        "personas_grounded",
        _UP,
        "ratio of the interviewees that rest on an observation from a document",
        lambda data: _linked_ratio(data, "persona", "grounded_in"),
    ),
    Metric(
        "requirements_sourced",
        _UP,
        "ratio of the requirements of the specification that are based on the analysis",
        lambda data: _linked_ratio(data, "spec_requirement", DERIVED_FROM),
    ),
    Metric(
        "needs_quoted",
        _UP,
        "ratio of the raw requirements that quote an interview",
        lambda data: _linked_ratio(data, "raw_requirement", "evidenced_by"),
    ),
    Metric(
        "requirements_in_backlog",
        _UP,
        "ratio of the requirements of the specification that a backlog item covers",
        _requirements_in_backlog,
    ),
    Metric(
        "repeated_questions",
        _DOWN,
        "ratio of the interview questions that repeat an earlier one to the same interviewee",
        _repeated_questions,
    ),
    Metric(
        "answer_problems",
        _DOWN,
        "values of the answers of the models that broke a rule",
        lambda data: trace.count_events(data.spans, trace.ANSWER_PROBLEM),
    ),
    Metric(
        "failed_model_calls",
        _DOWN,
        "ratio of the model calls that ended with an error",
        _failed_ratio(trace.model_calls),
    ),
    Metric(
        "failed_tool_calls",
        _DOWN,
        "ratio of the tool calls that ended with an error",
        _failed_ratio(trace.tool_calls),
    ),
    Metric("cost_usd", _USE, "cost of the model calls", lambda data: data.record.cost_usd),
    Metric("duration_s", _USE, "seconds from the idea to the end", lambda d: d.record.duration_s),
    Metric("input_tokens", _USE, "tokens sent to the models", _tokens(trace.INPUT_TOKENS)),
    Metric("output_tokens", _USE, "tokens written by the models", _tokens(trace.OUTPUT_TOKENS)),
    Metric("cache_read", _INFO, "ratio of the input tokens read from the cache", _cache_read_ratio),
    Metric(
        "model_calls", _INFO, "calls to a model", lambda data: len(trace.model_calls(data.spans))
    ),
    Metric("tool_calls", _INFO, "calls of a tool", lambda data: len(trace.tool_calls(data.spans))),
    Metric("steps", _INFO, "steps of the workflow", _steps),
    Metric("open_problems", _INFO, "open issues, conflicts and ambiguities", _open_problems),
    Metric("personas", _INFO, "interviewees", _count_of("persona")),
    Metric(
        "requirements", _INFO, "requirements of the specification", _count_of("spec_requirement")
    ),
    Metric("backlog_items", _INFO, "epics and user stories", _count_of("backlog_item")),
)
BY_NAME = {metric.name: metric for metric in METRICS}


def measure(data: RunData) -> dict[str, float | None]:
    """Every metric of a run by its name. A run that failed stopped early, so what it used is not
    measured: it would make a variant that fails look cheap."""
    has_failed = data.record.error is not None
    return {
        metric.name: None if has_failed and metric.role is Role.RESOURCE else metric.of(data)
        for metric in METRICS
    }
