"""The rules of the review loop, held in code.

The validator says what it found; whether that holds up the run is decided here, so that the loop
ends and the user decides:

- Only a fact the code holds blocks: a finding of the checks of the code, or a request of the user
  that no step carried out or that a step declined.
- Everything a model judges, however severe it calls it, is a remark: the user reads it and may
  have it fixed. It starts no repair and no new round by itself.
- A point is asked of the user once. What they answered stays in the report and is not asked
  again.
- A point is repaired at most `MAX_FIX_ROUNDS` times by the run's own account; after that the user
  accepts it as it is or asks for another repair.
- A point whose answer was a value the user typed is closed by the code once that value is written
  into an item the point flags.
- A document passes when no open point blocks it.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering.ledger import FOR_BACKLOG, Request

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

# The repairs after which a point that is still open waits for the user's decision.
MAX_FIX_ROUNDS = 2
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

    def full(self, backlog_point: bool) -> bool:
        return self.full_backlog if backlog_point else self.full_spec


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
    # The run itself knows it is not done: no step carried it out, or one declined it. False when
    # only the check says so, which is a judgement of a model.
    by_code: bool = True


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
        by_code = False
        if not answers or answers[-1].get("action") == FOR_BACKLOG:
            why.append(words["unmet"])
            by_code = True
        elif answers[-1].get("action") == "declined":
            why.append(words["declined"].format(note=answers[-1].get("note", "")))
            by_code = True
        if judged is not None:
            why.append(words["open"].format(note=judged.note))
        if not why:
            continue
        found.append(
            OpenRequest(
                request,
                words["title"].format(words=_short(request.text)),
                " ".join([words["asked"].format(words=request.text), *why]),
                by_code,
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
    "MAX_FIX_ROUNDS",
    "Look",
    "OpenRequest",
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
