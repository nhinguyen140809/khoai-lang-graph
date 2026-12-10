"""How many people a run interviews and how many documents it reads.

The numbers of the run settings are the same for every idea. When the user has set none, the
planner names the kinds of people this idea needs and the views on which the people of one kind
differ, the code counts the interviewees from them, the user confirms the numbers at the questions
about the idea, and the answer holds for the project. Numbers that the user set themselves always
stand.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

QUESTION_KEY = "research_scale"
# The highest `target_personas_num` and `target_sources_num` of the definition.
LOWEST = 1
MOST_PEOPLE = 15
MOST_DOCUMENTS = 10
# The views of one kind of person that a proposal counts: at least two, so that the kind can be
# heard disagreeing, and no more than three, so that every kind finds room.
FEWEST_VIEWS = 2
MOST_VIEWS = 3
# The parameters that the choice replaces, by the name it is kept under.
PARAMETERS = {"personas": "target_personas_num", "sources": "target_sources_num"}

# The longest description of a choice that a review shows.
_DESCRIPTION_LENGTH = 200

_CHOICE = re.compile(r"^p(\d+)_s(\d+)$")
_PEOPLE = r"(\d+)\s*(?:interviewees?|personas?|people|persons?|users?|người)"
_DOCUMENTS = r"(\d+)\s*(?:documents?|sources?|docs?|tài liệu|nguồn)"

_WORDS = {
    "en": {
        "prompt": "How many people should I interview, and how many documents should I read?",
        "choice": "Up to {personas} interviewees, {sources} documents",
        "suggested": " (suggested)",
        "cost": "Up to {turns} interview questions.",
        "views": "Views of each kind: {kinds}.",
        "one": "One for each kind of person, so you hear one view of each.",
        "other": "Other numbers, please tell me",
        "chosen": "I will read up to {sources} documents and interview up to {personas} "
        "people, one for each view the documents record.",
        "ask": "Before I plan, please confirm how large the research should be.",
    },
    "vi": {
        "prompt": "Tôi nên phỏng vấn bao nhiêu người và đọc bao nhiêu tài liệu?",
        "choice": "Tối đa {personas} người, {sources} tài liệu",
        "suggested": " (đề xuất)",
        "cost": "Tối đa {turns} câu hỏi phỏng vấn.",
        "views": "Số góc nhìn mỗi loại người: {kinds}.",
        "one": "Mỗi loại một người, nên mỗi loại chỉ có một góc nhìn.",
        "other": "Số khác, tôi sẽ ghi rõ",
        "chosen": "Tôi sẽ đọc tối đa {sources} tài liệu và phỏng vấn tối đa "
        "{personas} người, mỗi người một góc nhìn có trong tài liệu.",
        "ask": "Trước khi lập kế hoạch, bạn xác nhận giúp quy mô khảo sát nhé.",
    },
}


def bounded(number: int, highest: int = MOST_PEOPLE) -> int:
    return max(LOWEST, min(highest, number))


def views_of(groups: Sequence[Any]) -> list[tuple[str, int]]:
    """How many interviewees each kind of person of a proposal takes: one for each of its views,
    two at least and three at most. Past the most a run interviews, every kind keeps its first
    view before any kind takes a further one."""
    wanted = [
        (
            " ".join(str(group.stakeholder).split()),
            max(FEWEST_VIEWS, min(MOST_VIEWS, len(set(group.viewpoints)))),
        )
        for group in groups
    ]
    counts = [0] * len(wanted)
    for view in range(1, MOST_VIEWS + 1):
        for index, (_, views) in enumerate(wanted):
            if view <= views and sum(counts) < MOST_PEOPLE:
                counts[index] += 1
    return [(name, count) for (name, _), count in zip(wanted, counts, strict=True)]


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


def question(proposal: Any, max_turns: int, language: str) -> dict[str, Any]:
    """The question about the numbers, as an interrupt carries a question: several views of each
    kind of person the planner names as the default, one person for each kind beside it, and room
    for other numbers.

    `proposal` has `groups`, each with a `stakeholder` and its `viewpoints`, and `sources`."""
    words = _WORDS.get(language, _WORDS["en"])
    views = views_of(proposal.groups)
    kinds = bounded(len(views))
    full = bounded(sum(count for _, count in views))
    # A document for each kind of person at the least, so that each is likely to speak in one.
    sources = bounded(max(int(proposal.sources), len(views)), MOST_DOCUMENTS)
    named = ", ".join(f"{name} {count}" for name, count in views if count)
    other = (kinds, words["one"]) if kinds < full else (bounded(full // 2), "")
    choices = []
    for people, about, is_suggested in (
        (full, words["views"].format(kinds=named), True),
        (other[0], other[1], False),
    ):
        label = words["choice"].format(personas=people, sources=sources)
        cost = words["cost"].format(turns=people * max_turns)
        choices.append(
            {
                "key": f"p{people}_s{sources}",
                "label": label + (words["suggested"] if is_suggested else ""),
                "requires_text": False,
                "description": _cut(f"{cost} {about}".strip(), _DESCRIPTION_LENGTH),
            }
        )
    if choices[0]["key"] == choices[1]["key"]:
        del choices[1]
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
        found["sources"] = bounded(int(documents[1]), MOST_DOCUMENTS)
    if not people and not documents:
        limits = (("personas", MOST_PEOPLE), ("sources", MOST_DOCUMENTS))
        for (name, highest), entry in zip(limits, re.findall(r"\d+", text), strict=False):
            found[name] = bounded(int(entry), highest)
    return found


def _numbers_of(keys: list[Any]) -> dict[str, int]:
    for key in keys:
        match = _CHOICE.match(str(key))
        if match:
            return {"personas": int(match[1]), "sources": int(match[2])}
    return {}


__all__ = [
    "LOWEST",
    "MOST_DOCUMENTS",
    "MOST_PEOPLE",
    "PARAMETERS",
    "QUESTION_KEY",
    "ask_text",
    "bounded",
    "chosen",
    "chosen_text",
    "question",
    "views_of",
]
