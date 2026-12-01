"""What the user is asked at a checkpoint, made from the review that the node before it wrote.

The definition gives a checkpoint a fixed prompt, fixed options and, when `agent_questions` is set,
room for questions of the agent. The node before the checkpoint knows what it just found, so it
writes a `ReviewOutput`: a prompt that fits this case, suggested answers for the options that ask
for feedback, and a few questions with a default each. `checkpoint_review` turns it into the
payload of the interrupt, dropping whatever does not hold the rules of a question, and
`describe_answers` turns the answers back into words for the agents that continue the run.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

MAX_QUESTIONS = 3
# The review of the rework that a failed validation sent back. Each issue that is the user's to
# decide needs its own question, and one left out stays open in the next validation.
MAX_REWORK_QUESTIONS = 6
MIN_CHOICES = 2
MAX_CHOICES = 4
# The most a client is sent. The agents are asked for less (`outputs`), so that what runs a little
# over is still read whole.
PROMPT_LENGTH = 600
DESCRIPTION_LENGTH = 200
QUESTION_LENGTH = 240
CHOICE_LENGTH = 60
FEEDBACK_LENGTH = 600
_SENTENCE_END = re.compile(r"[.!?…](?=\s|$)")

_KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
OTHER_KEY = "other"
OTHER_OPTION_KEY = "other"
OTHER_LABEL = "Something else, please tell me"
# The choice the server adds to a question about an open issue of the analysis: the user leaves the
# point to the people who were interviewed, and they are asked.
INTERVIEWEES_KEY = "ask_interviewees"
_INTERVIEWEES = {
    "en": ("Let the interviewees answer this", "One more round of interviews asks about it."),
    "vi": ("Để người được phỏng vấn trả lời", "Phỏng vấn thêm một vòng để hỏi điểm này."),
}


def _text(value: object, limit: int) -> str:
    """A text of the model, trimmed. One longer than `limit` is cut after its last whole sentence,
    when that keeps at least half of the room, and otherwise between words and marked."""
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    ends = [found.end() for found in _SENTENCE_END.finditer(text[: limit + 1])]
    whole = [end for end in ends if end <= limit]
    if whole and whole[-1] >= limit // 2:
        return text[: whole[-1]].strip()
    return cut_between_words(text, limit)


def cut_between_words(value: object, limit: int) -> str:
    """A text trimmed to `limit` characters, cut between words and marked where it is cut."""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:.") + "…"


# The question the server asks about an open point that no question of the agent is about, in the
# words around the point's title. It stays a question where an answer is quoted back with it.
_OPEN_POINT = {
    "en": "How should this be settled: {title}?",
    "vi": "Nên giải quyết điểm này thế nào: {title}?",
}


def open_point_question(
    key: str, title: str, readings: Sequence[object], language: str, *, asked: str = ""
) -> dict[str, Any]:
    """The question about the open issue `key`, made from the issue itself: the question it asks
    (`asked`), or one around its title when it asks none, with its readings, or the resolutions
    proposed for it, as the choices. It has no default, since only the user may decide it; with
    fewer readings than a choice needs, the user writes the answer."""
    template = _OPEN_POINT.get(language, _OPEN_POINT["en"])
    room = QUESTION_LENGTH - len(template.format(title=""))
    texts = list(
        dict.fromkeys(" ".join(str(text).split()) for text in readings if str(text).strip())
    )
    texts = texts[:MAX_CHOICES]
    choices = []
    for number, text in enumerate(texts, start=1):
        label = cut_between_words(text, CHOICE_LENGTH)
        choice = {"key": f"reading_{number}", "label": label}
        if label != text:
            choice["description"] = text
        choices.append(choice)
    return {
        "key": "open_" + re.sub(r"[^a-z0-9]", "_", key.lower())[:35],
        "kind": "single_select" if len(choices) >= MIN_CHOICES else "free_text",
        "prompt": cut_between_words(asked, QUESTION_LENGTH)
        if asked.strip()
        else template.format(title=cut_between_words(title, room)),
        "choices": choices if len(choices) >= MIN_CHOICES else [],
        "default_choice_keys": [],
        "open_default": True,
        "issue": key,
    }


def with_first_line(line: str, prompt: str) -> str:
    """`line` before `prompt`, within the length of a prompt; the prompt is cut between words."""
    room = PROMPT_LENGTH - len(line) - 1
    if len(prompt) > room:
        prompt = prompt[: max(room - 1, 0)].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
    return f"{line} {prompt}".strip()


def checkpoint_review(spec: Mapping[str, Any], brief: Mapping[str, Any] | None) -> dict[str, Any]:
    """The prompt, the options and the questions of a checkpoint for this case.

    The options keep the words of the definition: an option leads where the definition says, and an
    agent that renamed one promised a route the run does not take. The agent only suggests what to
    type for an option that asks for feedback. Without a brief, or for what the brief leaves out,
    the definition's own words stand. Questions
    of the agent come only when the checkpoint allows them (`agent_questions`), at most
    `MAX_QUESTIONS`, or `MAX_REWORK_QUESTIONS` when the brief is that of a rework the validation
    sent back (`validation_rework`, which the server sets and the model cannot)."""
    brief = brief or {}
    prompt = _text(brief.get("prompt"), PROMPT_LENGTH) or str(spec.get("prompt", ""))
    suggestions = {
        str(entry.get("key")): entry
        for entry in brief.get("options") or []
        if isinstance(entry, dict)
    }
    options: list[dict[str, Any]] = []
    for option in spec.get("options", []):
        merged = dict(option)
        suggestion = suggestions.get(str(option["key"]), {})
        feedback = _text(suggestion.get("suggested_feedback"), FEEDBACK_LENGTH)
        if feedback and option.get("requires_feedback") and option["key"] != OTHER_OPTION_KEY:
            merged["suggested_feedback"] = feedback
        options.append(merged)
    questions = [dict(question) for question in spec.get("questions", [])]
    if spec.get("agent_questions"):
        taken = {str(question["key"]) for question in questions}
        asked = 0
        room = MAX_REWORK_QUESTIONS if brief.get("validation_rework") else MAX_QUESTIONS
        for raw in brief.get("questions") or []:
            question = agent_question(raw, taken)
            if question is None:
                continue
            taken.add(question["key"])
            questions.append(question)
            asked += 1
            if asked == room:
                break
    # Questions that the server writes itself come after those of the agent and take none of
    # their room.
    questions.extend(dict(question) for question in brief.get("fixed_questions") or [])
    return {"prompt": prompt, "options": options, "questions": questions}


def agent_question(raw: object, taken: set[str]) -> dict[str, Any] | None:
    """A question of the agent as the interrupt carries it, or None when it breaks a rule."""
    if not isinstance(raw, dict):
        return None
    key = str(raw.get("key") or "")
    prompt = _text(raw.get("prompt"), QUESTION_LENGTH)
    kind = raw.get("kind")
    if not _KEY.match(key) or key in taken or not prompt:
        return None
    if kind == "free_text":
        return {
            "key": key,
            "type": "free_text",
            "prompt": prompt,
            "required": False,
            "choices": [],
            "min_selected": None,
            "max_selected": None,
            "default_answer": None,
            "source": "agent",
        }
    if kind not in {"single_select", "multi_select"}:
        return None
    choices = _choices(raw.get("choices"))
    if len(choices) < MIN_CHOICES:
        return None
    keys = [choice["key"] for choice in choices]
    wanted = [str(key) for key in raw.get("default_choice_keys") or [] if str(key) in keys]
    default = wanted[:1] if kind == "single_select" else wanted
    # `open_default` is set by the server for a question that only the user may decide.
    unanswered = bool(raw.get("open_default"))
    if not default and not unanswered:
        default = keys[:1]
    # The user may always say something the choices do not.
    choices.append({"key": OTHER_KEY, "label": OTHER_LABEL, "requires_text": True})
    return {
        "key": key,
        "type": kind,
        "prompt": prompt,
        # Leaving it alone accepts the default, so the review can be approved without a word.
        "required": False,
        "choices": choices,
        "min_selected": 1 if kind == "multi_select" else None,
        "max_selected": None,
        "default_answer": None
        if unanswered
        else {"choice_keys": default, "text": None, "number": None},
        "source": "agent",
    }


def _choices(raw: object) -> list[dict[str, Any]]:
    """The choices of a question that are valid, each key once, at most four."""
    choices: list[dict[str, Any]] = []
    seen: set[str] = {OTHER_KEY}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        key = str(entry.get("key") or "")
        whole = " ".join(str(entry.get("label") or "").split())
        label = cut_between_words(whole, CHOICE_LENGTH)
        if not _KEY.match(key) or key in seen or key == INTERVIEWEES_KEY or not label:
            continue
        seen.add(key)
        choice: dict[str, Any] = {"key": key, "label": label, "requires_text": False}
        description = str(entry.get("description") or "").strip()
        if label != whole and not description.startswith(whole):
            # What a label has no room for is what the user picks too: it opens the description.
            description = f"{whole.rstrip('.')}. {description}"
        description = cut_between_words(description, DESCRIPTION_LENGTH)
        if description:
            choice["description"] = description
        choices.append(choice)
    return choices[:MAX_CHOICES]


def leaves_to_interviewees(line: str) -> bool:
    """Whether a line of answers leaves its question to the interviewees."""
    return any(line.rstrip().endswith(label) for label, _ in _INTERVIEWEES.values())


def offer_interviewees(questions: Sequence[dict[str, Any]], language: str) -> list[dict[str, Any]]:
    """The questions with the choice that leaves the point to the interviewees, before "something
    else". A question without choices stays as it is."""
    label, description = _INTERVIEWEES.get(language, _INTERVIEWEES["en"])
    offered = []
    for question in questions:
        choices = [dict(choice) for choice in question.get("choices", [])]
        keys = [choice["key"] for choice in choices]
        if choices and INTERVIEWEES_KEY not in keys:
            place = keys.index(OTHER_KEY) if OTHER_KEY in keys else len(choices)
            choices.insert(
                place,
                {
                    "key": INTERVIEWEES_KEY,
                    "label": label,
                    "description": description,
                    "requires_text": False,
                },
            )
        offered.append({**question, "choices": choices})
    return offered


def left_to_interviewees(line: str) -> bool:
    """Whether a line of the answers leaves its point to the interviewees: it decides nothing."""
    return any(line.rstrip().endswith(label) for label, _description in _INTERVIEWEES.values())


# The line that opens the answers of a review in the feedback of its outcome.
ANSWERS_HEADING = "What the user decided at the review:"


def describe_answers(questions: Sequence[Mapping[str, Any]], answers: Mapping[str, Any]) -> str:
    """The answers to the questions of the agent as lines of words, for the agents that go on.

    A question that was not answered counts as answered with its default, which the user accepted
    by leaving it. Questions of the definition are left out: the option and the feedback carry
    them."""
    lines: list[str] = []
    for question in questions:
        if question.get("source") != "agent":
            continue
        answer = answers.get(str(question["key"])) or question.get("default_answer") or {}
        text = _answer_words(question, answer)
        if text:
            lines.append(f"- {question['prompt']} {text}{_where(question)}")
    if not lines:
        return ""
    return "\n".join([ANSWERS_HEADING, *lines])


def own_words(question: Mapping[str, Any], answer: Mapping[str, Any]) -> str:
    """What an answer says in words: the labels of the choices and what was typed, without the
    label of "something else", which says nothing itself; the number of a number question."""
    chosen = [key for key in answer.get("choice_keys") or [] if str(key) != OTHER_KEY]
    words = _answer_words(question, {**answer, "choice_keys": chosen})
    number = answer.get("number")
    return words or ("" if number is None else str(number))


def _where(question: Mapping[str, Any]) -> str:
    """The open point an answer is about, and where it is, for the step that has to fix it."""
    about = question.get("about")
    if not about:
        return ""
    items = ", ".join(about.get("items") or [])
    return f" (point {about['key']}" + (f", in {items})" if items else ")")


def _answer_words(question: Mapping[str, Any], answer: Mapping[str, Any]) -> str:
    # A label that was cut is read with its description, so that no decision is kept half said.
    # A choice that stands for longer words (`says`) is read as those words.
    labels = {
        str(choice["key"]): str(choice["says"])
        if choice.get("says")
        else f"{choice['label']} ({choice['description']})"
        if str(choice["label"]).endswith("…") and choice.get("description")
        else str(choice["label"])
        for choice in question.get("choices", [])
    }
    chosen = [labels.get(str(key), str(key)) for key in answer.get("choice_keys") or []]
    text = str(answer.get("text") or "").strip()
    parts = [", ".join(chosen)] if chosen else []
    if text:
        parts.append(text if not chosen else f"({text})")
    return " ".join(parts)
