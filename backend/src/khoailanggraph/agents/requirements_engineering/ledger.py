"""The requests of the user that the specification has to answer for.

Reaching the step that does the work is not enough: a model can read a request and go on as if it
had not. Every request of the run that concerns the specification gets an id; the engineer says for
each what it did, and the code holds the answer to what the pass changed. A request without an
answer that holds stays open: the next pass is asked again, and the end of the run says so.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering import review

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

# The reviews whose words and answers the requirement engineer reads, and the questions asked
# before them.
_REVIEWS_OF_THE_SPECIFICATION = ("ask_spec", "checkpoint_spec")
_ANSWERS_OF_THE_ANALYSIS = ("ask_analysis", "checkpoint_analysis")
_NOTE_LENGTH = 90


@dataclass(frozen=True)
class Request:
    """One thing the user asked for or decided."""

    key: str
    text: str
    # The ids of every time the same words were said that no pass has answered, `key` included.
    keys: tuple[str, ...] = ()


def requests_of(outcomes: Sequence[Mapping[str, Any]], messages: Iterable[str]) -> list[Request]:
    """The requests of the run: what each message asked (as the intent router restated it), what
    the user wrote at a review of the specification, and each answer they gave about the analysis
    or the specification, oldest first within the messages and within the reviews."""
    found: list[Request] = []

    def add(key: str, text: str) -> None:
        said = " ".join(text.split())
        if said:
            found.append(Request(key, said, (key,)))

    for number, message in enumerate(messages, start=1):
        add(f"M-{number}", message)
    for number, outcome in enumerate(outcomes, start=1):
        node = str(outcome.get("node"))
        if outcome.get("automatic") or node not in (
            *_REVIEWS_OF_THE_SPECIFICATION,
            *_ANSWERS_OF_THE_ANALYSIS,
        ):
            continue
        written, _, answers = str(outcome.get("feedback") or "").partition(review.ANSWERS_HEADING)
        if node in _REVIEWS_OF_THE_SPECIFICATION:
            add(f"R-{number}", written)
        for line_number, line in enumerate(answers.strip().splitlines(), start=1):
            add(f"A-{number}-{line_number}", line.removeprefix("- "))
    return found


def open_requests(requests: Sequence[Request], settled: Collection[str]) -> list[Request]:
    """The requests that no pass has answered. The same words that wait twice are asked once, and
    words said again after they were answered are asked again."""
    waiting: dict[str, Request] = {}
    for entry in requests:
        if entry.key in settled:
            continue
        before = waiting.get(entry.text.casefold())
        keys = (*before.keys, entry.key) if before else (entry.key,)
        first = before.key if before else entry.key
        waiting[entry.text.casefold()] = Request(first, entry.text, keys)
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


def judge(
    answers: Iterable[Any],
    open_requests: Sequence[Request],
    *,
    changed: Collection[str],
    standing: Collection[str],
    frame_changed: bool,
) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Which open requests this pass settled, and what the user is told about each.

    `changed` names the requirements this pass wrote, replaced or took out, by key and by the ref
    of the draft; `standing` the ones the specification holds after it. An answer settles its
    request only when it holds: `applied` when something it names changed, `already_met` when what
    it names stands, `declined` when it says why."""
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
        if answer.action == "applied":
            holds = bool(items & set(changed)) or (answer.frame and frame_changed)
            said, failed = "Applied", "said to be applied, but nothing it names changed"
        elif answer.action == "already_met":
            holds = answer.frame or (bool(items) and items <= set(standing))
            said, failed = "Already met", "said to be met, but it names no standing requirement"
        else:
            holds = bool(why)
            said, failed = "Not applied", "declined with no reason"
        if not holds:
            notes.append(f'Still open, {failed}: "{about}".')
            continue
        for key in request.keys or (request.key,):
            settled[key] = {"action": str(answer.action), "note": why}
        notes.append(f'{said}: "{about}". {why}'.rstrip())
    return settled, notes


def _short(text: str) -> str:
    if len(text) <= _NOTE_LENGTH:
        return text
    return text[:_NOTE_LENGTH].rsplit(" ", 1)[0] + "..."


__all__ = ["Request", "claimed", "judge", "listing", "open_requests", "requests_of"]
