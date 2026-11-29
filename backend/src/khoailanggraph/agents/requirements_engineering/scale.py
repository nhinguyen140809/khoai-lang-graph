"""How many people a run interviews and how many documents it reads.

The numbers of the run settings are the same for every idea. When the user has set none, the
planner proposes them for this idea, the user confirms them at the questions about the idea, and
the answer holds for the project. Numbers that the user set themselves always stand.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

QUESTION_KEY = "research_scale"
# The bounds of `target_personas_num` and `target_sources_num` in the definition.
LOWEST = 1
HIGHEST = 10
# The parameters that the choice replaces, by the name it is kept under.
PARAMETERS = {"personas": "target_personas_num", "sources": "target_sources_num"}

# The longest description of a choice that a review shows.
_DESCRIPTION_LENGTH = 120

_CHOICE = re.compile(r"^p(\d+)_s(\d+)$")
_PEOPLE = r"(\d+)\s*(?:interviewees?|personas?|people|persons?|users?|người)"
_DOCUMENTS = r"(\d+)\s*(?:documents?|sources?|docs?|tài liệu|nguồn)"

_WORDS = {
    "en": {
        "prompt": "How many people should I interview, and how many documents should I read?",
        "choice": "{personas} interviewees, {sources} documents",
        "suggested": " (suggested)",
        "cost": "Up to {turns} interview questions.",
        "other": "Other numbers, please tell me",
        "chosen": "I will read up to {sources} documents and interview {personas} people.",
        "ask": "Before I plan, please confirm how large the research should be.",
    },
    "vi": {
        "prompt": "Tôi nên phỏng vấn bao nhiêu người và đọc bao nhiêu tài liệu?",
        "choice": "{personas} người, {sources} tài liệu",
        "suggested": " (đề xuất)",
        "cost": "Tối đa {turns} câu hỏi phỏng vấn.",
        "other": "Số khác, tôi sẽ ghi rõ",
        "chosen": "Tôi sẽ đọc tối đa {sources} tài liệu và phỏng vấn {personas} người.",
        "ask": "Trước khi lập kế hoạch, bạn xác nhận giúp quy mô khảo sát nhé.",
    },
}


def bounded(number: int) -> int:
    return max(LOWEST, min(HIGHEST, number))


def chosen_text(personas: int, sources: int, language: str) -> str:
    """The sentence that tells the user the size the research has."""
    words = _WORDS.get(language, _WORDS["en"])
    return words["chosen"].format(personas=personas, sources=sources)


def ask_text(language: str) -> str:
    """What the user is told when the size of the research is the only thing left to ask."""
    return _WORDS.get(language, _WORDS["en"])["ask"]


def _cut(text: str, limit: int) -> str:
    """`text` within `limit` characters, cut between words."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


def question(
    proposal: Any, defaults: tuple[int, int], max_turns: int, language: str
) -> dict[str, Any]:
    """The question about the numbers, as an interrupt carries a question: the proposal of the
    planner as the default, the numbers of the settings beside it, or twice the proposal when
    they are the same, and room for other numbers.

    `proposal` has `personas`, `sources` and `reason`; `defaults` are the numbers of the
    settings."""
    words = _WORDS.get(language, _WORDS["en"])
    suggested = (bounded(int(proposal.personas)), bounded(int(proposal.sources)))
    other = defaults
    if other == suggested:
        other = (bounded(suggested[0] * 2), bounded(suggested[1] * 2))
    if other == suggested:
        other = (bounded(suggested[0] // 2), bounded(suggested[1] // 2))
    reason = " ".join(str(proposal.reason).split())
    choices = []
    for (personas, sources), is_suggested in ((suggested, True), (other, False)):
        label = words["choice"].format(personas=personas, sources=sources)
        cost = words["cost"].format(turns=personas * max_turns)
        choices.append(
            {
                "key": f"p{personas}_s{sources}",
                "label": label + (words["suggested"] if is_suggested else ""),
                "requires_text": False,
                "description": _cut(f"{cost} {reason}".strip(), _DESCRIPTION_LENGTH)
                if is_suggested
                else cost,
            }
        )
    choices.append({"key": "other", "label": words["other"], "requires_text": True})
    return {
        "key": QUESTION_KEY,
        "type": "single_select",
        "prompt": words["prompt"],
        "required": False,
        "choices": choices,
        "min_selected": None,
        "max_selected": None,
        "default_answer": {"choice_keys": [choices[0]["key"]], "text": None, "number": None},
        "source": "agent",
    }


def chosen(asked: Mapping[str, Any], answer: Mapping[str, Any] | None) -> dict[str, int]:
    """The numbers the user chose for the question `asked`; leaving it alone takes the proposal.

    Words of the user are read for a number of people and a number of documents, in either order;
    two numbers without those words are people and documents, and one is people. A number the
    words do not give stays that of the proposal."""
    given = answer or asked.get("default_answer") or {}
    default = _numbers_of((asked.get("default_answer") or {}).get("choice_keys") or [])
    picked = _numbers_of(given.get("choice_keys") or [])
    if picked:
        return picked
    text = str(given.get("text") or "").casefold()
    people = re.search(_PEOPLE, text)
    documents = re.search(_DOCUMENTS, text)
    found = dict(default)
    if people:
        found["personas"] = bounded(int(people[1]))
    if documents:
        found["sources"] = bounded(int(documents[1]))
    if not people and not documents:
        numbers = [bounded(int(entry)) for entry in re.findall(r"\d+", text)]
        found.update(zip(("personas", "sources"), numbers, strict=False))
    return found


def _numbers_of(keys: list[Any]) -> dict[str, int]:
    for key in keys:
        match = _CHOICE.match(str(key))
        if match:
            return {"personas": int(match[1]), "sources": int(match[2])}
    return {}


__all__ = [
    "HIGHEST",
    "LOWEST",
    "PARAMETERS",
    "QUESTION_KEY",
    "ask_text",
    "bounded",
    "chosen",
    "chosen_text",
    "question",
]
