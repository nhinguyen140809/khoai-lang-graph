"""The rules of the review loop, held in code.

The validator says what it found and how severe it is; whether that holds up the run is decided
here, so that the loop ends and the user decides:

- The first check of a document is a full review: what it finds of high or medium severity blocks.
- Every later check verifies: the points that are open, and what changed since the last check. A
  point it finds only now blocks when it is of high severity and lies in what changed. Anything
  else it finds is a remark, which the user reads and may have fixed, and which blocks nothing.
- The check of the finished documents does not open the specification the user approved again,
  except for a point of high severity.
- A point is repaired at most `MAX_FIX_ROUNDS` times by the run's own account; after that the user
  accepts it as it is or asks for another repair.
- A point the user asked `MAX_ANSWERS` times to have changed blocks no more: the user is told what
  is still missing, once, and after their second answer it is a remark.
- A point whose answer was a value the user typed is closed by the code once that value is written
  into an item the point flags.
- A document passes when no open point blocks it.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering.ledger import FOR_BACKLOG, Request

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

# The repairs after which a point that is still open waits for the user's decision.
MAX_FIX_ROUNDS = 2
# The times a user asks for a point to be changed before it stops blocking.
MAX_ANSWERS = 2
# A rework is big, and the user is offered a full review again, when it changed at least this share
# of the requirements, and at least this many.
BIG_REWORK_SHARE = 0.2
BIG_REWORK_MIN = 5
# The title of the point a check raises for a check of its list that failed with no point behind it.
CHECK_TITLE = "Check not passed: "


@dataclass(frozen=True)
class Look:
    """What one check looks at."""

    # The backlog is judged: the check of the finished documents.
    final: bool
    # The first review of the specification, or one the user asked for again.
    full_spec: bool
    full_backlog: bool
    # The items written again or added since the last check.
    changed: frozenset[str] = frozenset()
    # Something was taken out or the frame changed: a point about that has no item to name.
    unplaced: bool = False

    def full(self, backlog_point: bool) -> bool:
        return self.full_backlog if backlog_point else self.full_spec


@dataclass(frozen=True)
class Point:
    """What decides whether one open point blocks."""

    severity: str
    # The point is one the backlog manager can fix.
    backlog: bool = False
    flags: frozenset[str] = field(default_factory=frozenset)
    # A fact the code holds, not a judgement: a finding of the checks of the code, a request of
    # the user that is not carried out, a check that was not made.
    certain: bool = False
    # For a point carried from the last check, whether it blocked there; None for a new one.
    blocked: bool | None = None
    # The user approved the specification with this point open, and what it flags is unchanged.
    accepted: bool = False
    # How many times the user asked for the point to be changed.
    answered: int = 0


def blocks(point: Point, look: Look) -> bool:
    """Whether an open point holds up the pass of the documents."""
    if point.certain:
        return True
    if point.accepted or point.answered >= MAX_ANSWERS:
        return False
    changed = bool(point.flags & look.changed) or (not point.flags and look.unplaced)
    serious = point.severity == "high"
    if point.blocked is not None:
        # What blocked stays until it is fixed or the user decides it; a remark starts to block
        # only when a change made it serious.
        return point.blocked or (serious and changed)
    if look.full(point.backlog):
        return point.severity in {"high", "medium"}
    if not serious:
        return False
    # The approved specification is opened again for a serious point wherever it lies.
    return changed or (look.final and not point.backlog)


def verdict(blocking: Collection[object]) -> str:
    return "fail" if blocking else "pass"


def capped(rounds: Mapping[str, int], key: str) -> bool:
    """Whether a point has had its repairs and waits for the user."""
    return int(rounds.get(key, 0)) >= MAX_FIX_ROUNDS


_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# The fields of an item that say why, not what: a value named only there is not written into it.
_REASONS = frozenset({"rationale"})


def numbers_in(text: str) -> frozenset[str]:
    return frozenset(found.replace(",", ".") for found in _NUMBER.findall(text))


def words_of(content: object) -> str:
    """Everything an item says, however deep, without its reasons."""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        return " ".join(words_of(value) for key, value in content.items() if key not in _REASONS)
    if isinstance(content, list):
        return " ".join(words_of(value) for value in content)
    return ""


def value_written(awaited: Mapping[str, Any], texts: Mapping[str, str]) -> str:
    """The item into which the value the user typed has been written since they typed it, else
    empty. `awaited` holds the numbers of that value and, for each item the point flags, the
    numbers it held then; `texts` is what each item says now. Every number of the value has to be
    new in one item: a value with no number is the check's to judge."""
    wanted = {str(number) for number in awaited.get("numbers") or []}
    if not wanted:
        return ""
    for item, before in (awaited.get("had") or {}).items():
        if item in texts and wanted <= numbers_in(texts[item]) - {str(n) for n in before}:
            return str(item)
    return ""


def changed_since(checked: Mapping[str, str], now: Mapping[str, str]) -> frozenset[str]:
    """The items that are new or say something else than at the last check (`checked`)."""
    return frozenset(key for key, said in now.items() if checked.get(key) != said)


def removed_since(checked: Mapping[str, str], now: Mapping[str, str]) -> frozenset[str]:
    return frozenset(checked.keys() - now.keys())


def is_big(changed: int, total: int) -> bool:
    """Whether a rework changed so much that the user is offered a full review again."""
    return changed >= max(BIG_REWORK_MIN, math.ceil(total * BIG_REWORK_SHARE))


_REQUEST_WORDS = {
    "en": {
        "title": "Not done yet: {words}",
        "asked": "You asked: “{words}”",
        "unmet": "The step that had to do it did not carry it out.",
        "declined": "It was not applied: {note}",
        "open": "The check says it is not done: {note}",
    },
    "vi": {
        "title": "Chưa làm xong: {words}",
        "asked": "Bạn đã yêu cầu: “{words}”",
        "unmet": "Bước phụ trách chưa thực hiện yêu cầu này.",
        "declined": "Yêu cầu không được áp dụng: {note}",
        "open": "Bước kiểm tra cho rằng chưa xong: {note}",
    },
}
_TITLE_ROOM = 45


@dataclass(frozen=True)
class OpenRequest:
    """A request of the user that a check found not carried out, as the point it becomes."""

    request: Request
    title: str
    description: str


def requests_not_done(
    requests: Iterable[Request],
    handled: Mapping[str, Mapping[str, str]],
    verdicts: Mapping[str, Any],
    language: str,
) -> list[OpenRequest]:
    """The requests the user made themselves that are not done. The check reads the documents, so
    one it says is `fixed` is done. Otherwise one is not done when the check says it is still open,
    when no step carried it out, or when the step declined it: the user decides then."""
    words = _REQUEST_WORDS.get(language, _REQUEST_WORDS["en"])
    found = []
    for request in requests:
        keys = request.keys or (request.key,)
        answers = [handled[key] for key in keys if key in handled]
        judged = next((verdicts[key] for key in keys if key in verdicts), None)
        if judged is not None and judged.status == "fixed":
            continue
        why = []
        if not answers or answers[-1].get("action") == FOR_BACKLOG:
            why.append(words["unmet"])
        elif answers[-1].get("action") == "declined":
            why.append(words["declined"].format(note=answers[-1].get("note", "")))
        if judged is not None:
            why.append(words["open"].format(note=judged.note))
        if not why:
            continue
        found.append(
            OpenRequest(
                request,
                words["title"].format(words=_short(request.text)),
                " ".join([words["asked"].format(words=request.text), *why]),
            )
        )
    return found


def _short(text: str) -> str:
    if len(text) <= _TITLE_ROOM:
        return text
    return text[:_TITLE_ROOM].rsplit(" ", 1)[0] + "…"


__all__ = [
    "BIG_REWORK_MIN",
    "BIG_REWORK_SHARE",
    "CHECK_TITLE",
    "MAX_ANSWERS",
    "MAX_FIX_ROUNDS",
    "Look",
    "OpenRequest",
    "Point",
    "blocks",
    "capped",
    "changed_since",
    "is_big",
    "numbers_in",
    "removed_since",
    "requests_not_done",
    "value_written",
    "verdict",
    "words_of",
]
