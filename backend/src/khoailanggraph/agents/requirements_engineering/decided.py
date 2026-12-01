"""What the user decided about the open issues of the analysis, held in code.

An issue the user answered is closed with their answer, whatever the agents write about it later.
An agent may say that the user decided something only with words the user said: a resolution that
claims a decision without them is not kept. How many issues are open is counted here and never
taken from what an agent wrote.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

ISSUE_KINDS = ("ambiguity_issue", "conflict")
# The shortest quote that can ground a claim: a word or two is in any text.
MIN_QUOTE = 8

_CLAIM = re.compile(
    r"\b(?:the user|you)\s+(?:(?:has|have)\s+)?"
    r"(?:chose|chosen|decided|picked|selected|confirmed|answered|asked|requested|approved|"
    r"accepted|ruled|said|stated)\b"
    r"|\byour answer:"
    r"|(?:người dùng|bạn)\s+đã\s+(?:chọn|quyết định|xác nhận|yêu cầu|trả lời|đồng ý)",
    re.IGNORECASE,
)

_WORDS = {
    "en": {
        "none": "No issue of the analysis is open.",
        "open": "Still open: {ambiguities} unclear point(s) and {conflicts} conflict(s).",
        "answered": "{count} of them you answered; they are not asked again. To change one, "
        "ask for changes and say how.",
        "assumed": "{count} assumption(s) of the analysis are not confirmed.",
    },
    "vi": {
        "none": "Bản phân tích không còn vấn đề nào mở.",
        "open": "Còn mở: {ambiguities} điểm chưa rõ và {conflicts} mâu thuẫn.",
        "answered": "{count} điểm trong đó bạn đã trả lời nên không hỏi lại. Muốn đổi, hãy "
        "yêu cầu sửa và ghi cách sửa.",
        "assumed": "{count} giả định của bản phân tích chưa được xác nhận.",
    },
}


def claims_the_user(text: str | None) -> bool:
    """Whether a text says that the user decided, picked or asked something."""
    return bool(_CLAIM.search(" ".join(str(text or "").split())))


def quoted(quote: str | None, said: Iterable[str], typed: Iterable[str] = ()) -> str:
    """The quote as it is kept when the user said these words (`said`), else empty.

    A short quote is in any text, so it counts only when it is the whole of something the user
    typed (`typed`): "1 month" as their answer grounds a claim, whatever its length."""
    wanted = " ".join(str(quote or "").split()).strip("\"'. ")
    if not wanted:
        return ""
    folded = wanted.casefold()
    if any(folded == " ".join(text.split()).strip("\"'. ").casefold() for text in typed):
        return wanted
    if len(wanted) < MIN_QUOTE:
        return ""
    return wanted if any(folded in " ".join(text.split()).casefold() for text in said) else ""


# What opens a resolution that is an answer of the user, and what follows one that quotes them.
# Both are written by the server: a text of an agent that carries them is a claim, and is held.
ANSWERED = "Your answer: "
SAID = '(You said: "'


def _title(item: Mapping[str, Any] | None) -> str:
    return " ".join(str((item or {}).get("content", {}).get("title") or "").split()).casefold()


def settled_by_the_user(
    items: Sequence[Mapping[str, Any]], answers: Mapping[str, str]
) -> dict[str, str]:
    """For each issue the user decided, the resolution that says so, by key.

    `items` are all the items of the analysis, the replaced ones included, and `answers` what the
    questions of this run settled. An issue is theirs when its resolution carries their answer or
    their words, when a question settled it, or when it replaces an issue of the same title that
    is theirs: a point written again under another key is the same point. Under another title it
    may be another question, which their answer does not reach."""
    issues = {str(item["key"]): item for item in items if item["kind"] in ISSUE_KINDS}
    own: dict[str, str] = {}
    for key, item in issues.items():
        resolution = str(item["content"].get("resolution") or "")
        if str(item["content"].get("status")) == "resolved" and (
            resolution.startswith(ANSWERED) or SAID in resolution
        ):
            own[key] = resolution
    for key, answer in answers.items():
        own.setdefault(key, f"{ANSWERED}{answer}")

    def inherited(key: str, seen: set[str]) -> str:
        if key in own or key in seen or key not in issues:
            return own.get(key, "")
        seen.add(key)
        for link in issues[key].get("links", []):
            if link["link_type"] != "supersedes":
                continue
            for target in link["targets"]:
                same = _title(issues.get(str(target))) == _title(issues[key])
                if same and (found := inherited(str(target), seen)):
                    return found
        return ""

    return {key: found for key in {*issues, *own} if (found := inherited(key, set()))}


def open_issues(items: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The ambiguities and conflicts of `items`, the live ones of the analysis, that are open."""
    return [
        item
        for item in items
        if item["kind"] in ISSUE_KINDS and str(item["content"].get("status")) == "open"
    ]


def count_line(
    items: Sequence[Mapping[str, Any]], language: str, answered: Collection[str] = ()
) -> str:
    """How many issues are open, as the user is told, and how many of those the user answered."""
    words = _WORDS.get(language, _WORDS["en"])
    found = open_issues(items)
    if not found:
        return words["none"]
    conflicts = sum(item["kind"] == "conflict" for item in found)
    line = words["open"].format(ambiguities=len(found) - conflicts, conflicts=conflicts)
    if kept := sum(str(item["key"]) in answered for item in found):
        line += f" {words['answered'].format(count=kept)}"
    return line


__all__ = [
    "ANSWERED",
    "ISSUE_KINDS",
    "claims_the_user",
    "count_line",
    "open_issues",
    "quoted",
    "settled_by_the_user",
]


def assumed_line(count: int, language: str) -> str:
    """How many assumptions wait for the user, empty when none does."""
    words = _WORDS.get(language, _WORDS["en"])
    return words["assumed"].format(count=count) if count else ""
