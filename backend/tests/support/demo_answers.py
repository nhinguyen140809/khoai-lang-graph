"""The answers of the demo dataset, by the schema that a request asks for, with the report, the
notes, the review and the titles that a scripted model writes around them."""

from __future__ import annotations

from typing import Any, cast


def invoke_demo(
    demo: Any,
    schema_name: str,
    system: str,
    user: str,
) -> dict[str, Any] | None:
    """Route one request to the demo dataset by schema name.

    The dataset carries its own call history (a `DemoCalls` on the demo
    object), so the number of a call counts every question of the run, no
    matter how many model clones answered it.
    """
    calls = getattr(demo, "calls", None)
    call_number = calls.next_call(schema_name) if calls is not None else 1
    handler = getattr(demo, schema_name, None)
    if handler is None:
        msg = f"the demo dataset has no answer for schema '{schema_name}'"
        raise LookupError(msg)
    answer = cast("dict[str, Any] | None", handler(system, user, call_number))
    if answer is None:
        return None
    return _with_reports(_with_titles(answer), schema_name)


# What each node says to the user in its report, as a scripted model writes it. The answers of the
# persona (`PersonaAnswerOutput`) have no report: they are the transcript, and the interviewer
# reports once, when it stops.
_REPORTS = {
    "PlannerOutput": "I read your idea and planned the interviews around who will use it.",
    "CorpusBuilderOutput": "I gathered the documents the interviewees will be based on.",
    "MinerOutput": "I read a document and noted what its stakeholders care about.",
    "GeneratorOutputV2": "I proposed the interviewees, each based on the evidence I found.",
    "PersonaRevisionOutput": "The interviewees stay as they are.",
    "GeneratorOutput": "I proposed the interviewees.",
    "AnalystOutput": "I turned the interviews into requirements and found a few open questions.",
    "EngineerOutput": "I wrote the specification from the analysis.",
    "BacklogOutput": "I turned the specification into a backlog of user stories.",
    "ValidatorOutput": "I checked the documents and listed what still needs a fix.",
    "IntentDirectiveOutput": "I will go back to the step your message is about.",
}


# The notes of the nodes that write some, as a scripted model writes them.
_NOTES = {
    "PlannerOutput": [
        {"kind": "doing", "text": "I am listing who the idea affects."},
        {"kind": "finding", "text": "The idea does not say who **approves** a session."},
    ],
}


# The notes of every other node that writes some: it says what it is doing, and nothing more.
_DEFAULT_NOTES = [{"kind": "doing", "text": "I am working through what I was given."}]


# What a node writes for the review that follows it, as a scripted model writes it.
_REVIEWS = {
    "GeneratorOutputV2": {
        "prompt": "I proposed the interviewees. Check that they cover the people who matter.",
        "options": [],
    },
    "AnalystOutput": {
        "prompt": (
            "I wrote the requirements analysis and found open questions. "
            "Check them, then approve it."
        ),
        "options": [
            {"key": "accept", "description": "The analysis goes on to the specification."},
            {
                "key": "reject_reanalyse",
                "description": "The analysis is written again, settling the open questions.",
                "suggested_feedback": "Settle the open questions in favour of the students.",
            },
        ],
        "questions": [],
    },
}


# What the documents say, for the outputs that may carry a summary of the artifact.
_SUMMARIES = {
    "PlannerOutput": "Three kinds of stakeholders and the topics to ask each of them about.",
    "AnalystOutput": "Students want fast booking, mentors want limits, an admin wants oversight.",
    "EngineerOutput": "The platform lets students find and book mentors, with verified profiles.",
    "BacklogOutput": "User stories for search, booking, mentor limits and moderation.",
}


def _with_reports(answer: dict[str, Any], schema_name: str) -> dict[str, Any]:
    """Give the answer of a node the `report` it must write, and a `summary` where it may."""
    if schema_name in _REPORTS:
        answer.setdefault("report", _REPORTS[schema_name])
    if schema_name in _SUMMARIES:
        answer.setdefault("summary", _SUMMARIES[schema_name])
    if schema_name in _REPORTS:
        answer.setdefault("notes", _NOTES.get(schema_name, _DEFAULT_NOTES))
    if schema_name in _REVIEWS:
        answer.setdefault("review", _REVIEWS[schema_name])
    return answer


# The drafts of an answer that carry a `title`, and the field a short name is cut from.
_TITLED_DRAFTS = {
    "raw_requirements": "statement",
    "analyzed_requirements": "statement",
    "latent_needs": "description",
    "assumptions": "statement",
    "ambiguity_issues": "description",
    "conflicts": "description",
    "issues": "description",
}
_TITLE_LIMIT = 60


def _short_name(text: str) -> str:
    """The first words of `text`, at most 60 characters, the way an agent names an item."""
    first = text.split(".", maxsplit=1)[0].strip()
    if len(first) <= _TITLE_LIMIT:
        return first
    cut = first[:_TITLE_LIMIT].rsplit(" ", 1)[0]
    return cut.rstrip(",;:")


def _with_titles(answer: dict[str, Any]) -> dict[str, Any]:
    """Give every draft of the scripted answer the `title` an agent must write."""
    for section, field in _TITLED_DRAFTS.items():
        for draft in answer.get(section, []):
            if isinstance(draft, dict) and "title" not in draft and field in draft:
                draft["title"] = _short_name(str(draft[field]))
    return answer
