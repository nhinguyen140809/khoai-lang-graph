"""The requests of the user that the steps of a run have to answer for.

Reaching the step that does the work is not enough: a model can read a request and go on as if it
had not. Every request of the run gets an id and the step that answers it; that step says what it
did, and the code holds the answer to what the pass changed. A request without an answer that
holds stays open: the next pass of the step is asked again, and the end of the run says so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering import review

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

ENGINEER = "requirement_engineer"
BACKLOG = "backlog_manager"
ANALYST = "analyst"


@dataclass(frozen=True)
class Unmet:
    """What the run knows was not carried out of a request: no claim of the kinds in `refutes`
    settles it."""

    missing: str
    refutes: frozenset[str] = frozenset({"applied", "already_met"})


# The engineer's action for a request that is about the backlog: the request waits for its step.
FOR_BACKLOG = "for_backlog"
_NOTE_LENGTH = 90
# How the line of an answer to an open point ends (`review.describe_answers`).
_POINT = re.compile(r"\(point ([A-Z]+-\d+)(?:, in ([^()]*))?\)$")


def point_of(text: str) -> tuple[str, frozenset[str]] | None:
    """The open point that a request answers, with the items the point is about; None for any
    other request."""
    found = _POINT.search(text)
    if found is None:
        return None
    items = (item.strip() for item in (found.group(2) or "").split(","))
    return found.group(1), frozenset(filter(None, items))


@dataclass(frozen=True)
class Request:
    """One thing the user asked for or decided."""

    key: str
    text: str
    # The ids of every time the same words were said that no pass has answered, `key` included.
    keys: tuple[str, ...] = ()
    # The step that answers it.
    step: str = ENGINEER
    # A change the user asked for in their own words, not an answer to a point or a question: the
    # checks verify it and list it as a point while it is not done.
    own: bool = False


def _step_of(outcome: Mapping[str, Any]) -> str | None:
    """The step that answers what the user said at a checkpoint, None when no step has to.

    "Something else" becomes a message, which the router sends to its step. A question the user
    left out sends no step back to work."""
    node = str(outcome.get("node"))
    option = str(outcome.get("option") or "")
    if option == review.OTHER_OPTION_KEY:
        return None
    changed = bool(outcome.get("changed", True))
    return {
        "checkpoint_plan": "planner",
        "ask_personas": "persona_generator" if changed else None,
        # The interviews and the analysis follow the review of the interviewees.
        "checkpoint_personas": ANALYST,
        "ask_analysis": ANALYST if changed else None,
        "checkpoint_analysis": ENGINEER if option == "accept" else ANALYST,
        "ask_spec": ENGINEER if changed else None,
        # The step that fixes what the user answered about the open issues; none when they left
        # them all.
        "ask_open_issues": str(outcome.get("revise") or "") or None,
        # What is said while approving the specification is for what comes next.
        "checkpoint_spec": BACKLOG if option == "ok" else ENGINEER,
    }.get(node)


def requests_of(
    outcomes: Sequence[Mapping[str, Any]], messages: Iterable[tuple[str, str]]
) -> list[Request]:
    """The requests of the run: what each message asked (the step the router sent it to, and the
    instruction it restated), what the user wrote at a review, and each answer they gave to a
    question, oldest first within the messages and within the checkpoints."""
    found: list[Request] = []

    def add(key: str, text: str, step: str, *, own: bool = False) -> None:
        said = " ".join(text.split())
        if said:
            found.append(Request(key, said, (key,), step, own))

    for number, (target, instruction) in enumerate(messages, start=1):
        # What the interviews are asked to find out, the analyst reports.
        add(f"M-{number}", instruction, ANALYST if target == "interviewer" else target, own=True)
    for number, outcome in enumerate(outcomes, start=1):
        step = None if outcome.get("automatic") else _step_of(outcome)
        if step is None:
            continue
        written, _, answers = str(outcome.get("feedback") or "").partition(review.ANSWERS_HEADING)
        add(f"R-{number}", written, step, own=True)
        # An answer that keeps something as it is asks no step for work.
        no_change = set(outcome.get("no_change") or [])
        own = set(outcome.get("own") or [])
        for line_number, line in enumerate(answers.strip().splitlines(), start=1):
            if line not in no_change:
                add(f"A-{number}-{line_number}", line.removeprefix("- "), step, own=line in own)
    return found


def open_requests(
    requests: Sequence[Request], handled: Mapping[str, Mapping[str, str]]
) -> list[Request]:
    """The requests that no pass has answered, each with the step that has to. The same words that
    wait twice for a step are asked once, and words said again after they were answered are asked
    again."""
    waiting: dict[tuple[str, str], Request] = {}
    for entry in requests:
        answered = handled.get(entry.key)
        if answered is not None and answered.get("action") != FOR_BACKLOG:
            continue
        step = BACKLOG if answered is not None else entry.step
        about = (step, entry.text.casefold())
        before = waiting.get(about)
        keys = (*before.keys, entry.key) if before else (entry.key,)
        own = entry.own or (before is not None and before.own)
        waiting[about] = Request(before.key if before else entry.key, entry.text, keys, step, own)
    return list(waiting.values())


def listing(open_requests: Sequence[Request]) -> str:
    """The open requests as the engineer reads them, empty when there are none."""
    if not open_requests:
        return ""
    return "\n".join(
        [
            "What the user asked or decided that no pass has answered yet. Give one entry of "
            "`requests` for each, by its id:",
            *(f"[{entry.key}] {entry.text}" for entry in open_requests),
        ]
    )


def claimed(answers: Iterable[Any], open_requests: Sequence[Request]) -> set[str]:
    """The items that the answers say a request of the user changed. A rework that is held to the
    issues of the validation may change these as well."""
    keys = {entry.key for entry in open_requests}
    return {
        str(item)
        for answer in answers
        if answer.request in keys and answer.action == "applied"
        for item in answer.items
    }


def reached(answers: Iterable[Any], open_requests: Sequence[Request]) -> set[str]:
    """The items that a pass may change or replace although they stand on what the user decided:
    for an answer to an open point, the point and the items it is about; for any other request, the
    items the pass says it changed for it."""
    given = {str(answer.request): answer for answer in answers}
    found: set[str] = set()
    for request in open_requests:
        answer = given.get(request.key)
        if answer is None or answer.action != "applied":
            continue
        point = point_of(request.text)
        if point is None:
            found |= {str(item) for item in answer.items}
        else:
            found |= {point[0], *point[1]}
    return found


def judge(  # noqa: PLR0913 - the answers, the requests and what the run knows of the pass
    answers: Iterable[Any],
    open_requests: Sequence[Request],
    *,
    changed: Collection[str],
    standing: Collection[str],
    frame_changed: bool,
    unmet: Mapping[str, Unmet] | None = None,
    earlier: Collection[str] | None = None,
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Which open requests this pass settled, and what the user is told about each.

    `changed` names the items this pass wrote, replaced or took out, by key and by the ref of the
    draft; `standing` the ones the document holds after it. An answer settles its request only
    when it holds: `applied` when something it names changed, `already_met` when what it names
    stands, `declined` or `for_backlog` when it says why. `unmet` names the requests that the
    run knows were not carried out, with what is missing and the claims that this refutes.
    `earlier` names the items the document held before the pass: with it, an answer to an open
    point is applied only when the pass changed the point or an item it is about, or wrote a new
    one, since a change elsewhere does not carry it out."""
    given = {str(answer.request): answer for answer in answers}
    settled: dict[str, dict[str, str]] = {}
    notes: list[str] = []
    for request in open_requests:
        about = _short(request.text)
        answer = given.get(request.key)
        if answer is None:
            notes.append(f'Not answered: "{about}".')
            continue
        items = {str(item) for item in answer.items}
        why = " ".join(str(answer.note).split())
        action = _what_was_done(answer, request, changed, frame_changed)
        known = unmet or {}
        lacking = next((known[key] for key in request.keys or (request.key,) if key in known), None)
        if lacking is not None and action in lacking.refutes:
            notes.append(f'Still open, {lacking.missing}: "{about}".')
            continue
        if action == "applied":
            holds = bool(items & set(changed)) or (answer.frame and frame_changed)
            said, failed = "Applied", "said to be applied, but nothing it names changed"
            if (
                holds
                and not (answer.frame and frame_changed)
                and _misses(request, changed, earlier)
            ):
                holds = False
                failed = "said to be applied, but nothing the point is about changed"
        elif action == "already_met":
            holds = answer.frame or (bool(items) and items <= set(standing))
            said, failed = "Already met", "said to be met, but it names nothing that stands"
        elif action == FOR_BACKLOG:
            holds = bool(why)
            said, failed = "Passed to the backlog", "passed on with no reason"
        else:
            holds = bool(why)
            said, failed = "Not applied", "declined with no reason"
        if not holds:
            notes.append(f'Still open, {failed}: "{about}".')
            continue
        for key in request.keys or (request.key,):
            settled[key] = {"action": action, "note": why}
        notes.append(f'{said}: "{about}". {why}'.rstrip())
    return settled, notes


def _misses(request: Request, changed: Collection[str], earlier: Collection[str] | None) -> bool:
    """Whether a pass left alone everything an answer to a point is about, and wrote nothing new."""
    point = point_of(request.text)
    if point is None or not point[1] or earlier is None:
        return False
    return not ({point[0], *point[1]} & set(changed) or set(changed) - set(earlier))


def _what_was_done(
    answer: Any, request: Request, changed: Collection[str], frame_changed: bool
) -> str:
    """The action of an answer as the facts of the pass have it: an answer to a point that says
    the point was met already, although the pass changed an item the point is about, or the frame,
    carried the answer out, and the history of that change has to say whose words led to it."""
    action = str(answer.action)
    point = point_of(request.text)
    if action != "already_met" or point is None:
        return action
    written = {str(item) for item in answer.items} & point[1] & set(changed)
    return "applied" if written or (answer.frame and frame_changed) else action


def changes_made(
    answers: Iterable[Any],
    open_requests: Sequence[Request],
    settled: Mapping[str, Mapping[str, str]],
    changed: Collection[str],
) -> list[tuple[Request, list[str]]]:
    """For each request that this pass settled with a change, the names of what it changed: of the
    items the answer names, those the pass did change."""
    given = {str(answer.request): answer for answer in answers}
    found = []
    for request in open_requests:
        if settled.get(request.key, {}).get("action") != "applied":
            continue
        items = sorted({str(item) for item in given[request.key].items} & set(changed))
        if items:
            found.append((request, items))
    return found


def _short(text: str) -> str:
    if len(text) <= _NOTE_LENGTH:
        return text
    return text[:_NOTE_LENGTH].rsplit(" ", 1)[0] + "..."


__all__ = [
    "FOR_BACKLOG",
    "Request",
    "Unmet",
    "changes_made",
    "claimed",
    "judge",
    "listing",
    "open_requests",
    "point_of",
    "reached",
    "requests_of",
]
