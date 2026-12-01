"""The open points of a review as questions the user answers one by one.

A user who sends work back has to say what is wrong with it, and what is wrong is on record: the
open issues of the analysis and of the last validation report. Each becomes a question that carries
the issue (`about`), so that a client can list them, and the answers reach the agents the way every
answer does: a line each, which the step that works on it has to answer for. The assumptions the
analyst made where nobody spoke are listed the same way. The code writes these questions; a model
only proposes the answers to a point that only the user can decide.

An answer either asks for a change, or keeps something as it is (a choice marked `keeps`): a point
of the check that the user says is none is closed, and an assumption they keep is confirmed. A point
left empty stays open, and no repair that runs by itself touches it. A remark is listed after the
points that block, and a point that was repaired as often as a run does by itself is offered to be
accepted as it is.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph.agents.requirements_engineering import review

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping, Sequence

# The question for whatever the user wants changed that no point is about.
OTHER_CHANGES_KEY = "other_changes"
# The question that offers to check the whole specification again after a big rework.
RECHECK_KEY = "full_recheck"
RECHECK_YES = "yes"
# The choice that closes a point of the check: the user says it is no problem.
DISMISS_KEY = "dismiss"
# What a point is about.
CHECK = "check"
ANALYSIS = "analysis"
ASSUMPTION = "assumption"
_TITLE_ROOM = 150

_WORDS = {
    "en": {
        "suggested": "Follow the suggestion",
        "says": "Fix it as suggested: {suggestion}",
        "own": "Write how to fix it",
        "else": "Anything else that should change? Leave it empty if not.",
        "decision": "My decision: {choice}",
        "decided_as_is": "My decision: {choice} Close this point and keep the documents as they "
        "are for it.",
        "needs": "Type {needs}.",
        "condition": "To pass: {condition}",
        "missing": "You answered this, and it is still not met: {note}",
        "unmet": "You answered this, and the check still lists it.",
        "twice": "You asked for this change {count} times, so it blocks nothing any more. Ask "
        "again only if you want another repair.",
        "dismiss": "Not a problem, close it",
        "dismissed": "This is not a problem: close it and leave the document as it is.",
        "assume": "Is this assumption right: {title}?",
        "keep": "Keep it",
        "kept": "Keep this assumption: it is right.",
        "correct": "Write what is true",
        "stale": "Note: {items} changed after this was written, and the check did not describe "
        "it again, so it may be settled already.",
        "earlier": "Your earlier answer about {item}: {answer}",
        "quote": "In {item}: “{quote}”",
        "remark": "A remark: it does not stop the documents from passing.",
        "capped": "Repaired {count} times and still open: accept it as it is, or ask for another "
        "repair.",
        "accept": "Accept it as it is",
        "accepted": "I accept this point as it is: close it and leave the document as it is.",
        "recheck": "The last changes wrote {changed} of {total} requirements again. Check the "
        "whole specification again?",
        "recheck_no": "No, check what changed",
        "recheck_yes": "Yes, check all of it again",
        "not_asked": "Not asked here, as it is a new subject: {question} To have it decided, "
        "ask for changes and write your answer.",
        "not_asked_more": "(One of {count} such questions; the step log lists them.)",
    },
    "vi": {
        "suggested": "Làm theo gợi ý",
        "says": "Sửa theo gợi ý: {suggestion}",
        "own": "Tự ghi cách sửa",
        "else": "Còn gì khác cần sửa không? Không có thì để trống.",
        "decision": "Tôi quyết định: {choice}",
        "decided_as_is": "Tôi quyết định: {choice} Đóng điểm này và giữ nguyên tài liệu ở điểm đó.",
        "needs": "Nhập {needs}.",
        "condition": "Để đạt: {condition}",
        "missing": "Bạn đã trả lời điểm này nhưng vẫn chưa đạt: {note}",
        "unmet": "Bạn đã trả lời điểm này nhưng bước kiểm tra vẫn còn nêu.",
        "twice": "Bạn đã yêu cầu sửa điểm này {count} lần nên nó không chặn nữa. Chỉ yêu cầu "
        "lại nếu bạn muốn sửa thêm.",
        "dismiss": "Không phải lỗi, đóng lại",
        "dismissed": "Đây không phải lỗi: đóng lại và giữ nguyên tài liệu.",
        "assume": "Giả định này có đúng không: {title}?",
        "keep": "Giữ nguyên",
        "kept": "Giữ giả định này: nó đúng.",
        "correct": "Ghi lại cho đúng",
        "stale": "Lưu ý: {items} đã đổi sau khi điểm này được viết, và bước kiểm tra không mô "
        "tả lại, nên có thể nó đã được giải quyết.",
        "earlier": "Câu bạn đã trả lời về {item}: {answer}",
        "quote": "Trong {item}: “{quote}”",
        "remark": "Ghi chú: điểm này không chặn tài liệu đạt.",
        "capped": "Đã sửa {count} lần mà vẫn còn: hãy chấp nhận như hiện tại, hoặc yêu cầu sửa "
        "thêm.",
        "accept": "Chấp nhận như hiện tại",
        "accepted": "Tôi chấp nhận điểm này như hiện tại: đóng lại và giữ nguyên tài liệu.",
        "recheck": "Lượt sửa vừa rồi viết lại {changed} trên {total} yêu cầu. Soát lại toàn bộ "
        "đặc tả?",
        "recheck_no": "Không, chỉ kiểm phần đã đổi",
        "recheck_yes": "Có, soát lại toàn bộ",
        "not_asked": "Chưa hỏi ở đây vì là chủ đề mới: {question} Muốn quyết định, hãy yêu cầu "
        "sửa và ghi câu trả lời của bạn.",
        "not_asked_more": "(Một trong {count} câu như vậy; nhật ký bước có ghi đủ.)",
    },
}
_RANK = {"high": 0, "medium": 1, "low": 2}


def analysis_points(issues: Sequence[Mapping[str, Any]], language: str) -> list[dict[str, Any]]:
    """A question for each open issue of the analysis, the most severe first: its readings, or the
    resolutions proposed for it, are the choices."""
    questions = []
    for entry in sorted(issues, key=_urgency):
        content = entry["content"]
        key = str(entry["key"])
        readings = content.get("proposed_resolutions") or content.get("interpretations") or []
        question = review.agent_question(
            review.open_point_question(
                key,
                str(content.get("title") or key),
                readings,
                language,
                asked=str(content.get("clarifying_question") or ""),
            ),
            set(),
        )
        if question is not None:
            questions.append({**question, "issue": key, "about": _about(entry, ANALYSIS)})
    return questions


def report_points(  # noqa: PLR0913 - the issues and what is known of each
    issues: Sequence[Mapping[str, Any]],
    language: str,
    decisions: Mapping[str, Sequence[Any]] | None = None,
    notes: Mapping[str, Sequence[str]] | None = None,
    *,
    remarks: Collection[str] = (),
    capped: Collection[str] = (),
) -> list[dict[str, Any]]:
    """A question for each open issue of a validation report: those that block first, the most
    severe first, then the `remarks`. A point in `capped` is offered to be accepted as it is.

    The user picks an answer to the decision the issue waits for, when the check proposed some
    (`decisions`, by key), and otherwise to follow the suggestion of the report, when it makes one.
    They can always write the fix, or say that the point is none. `notes` are added to what is
    wrong, by key."""
    words = _words(language)
    questions = []
    for entry in sorted(issues, key=lambda issue: (str(issue["key"]) in remarks, _urgency(issue))):
        content = entry["content"]
        key = str(entry["key"])
        title = str(content.get("title") or key)
        suggestion = " ".join(str(content.get("suggestion") or "").split())
        question = review.open_point_question(key, title, [], language)
        offered = list((decisions or {}).get(key) or [])[: review.MAX_CHOICES]
        if offered:
            choices = [
                _decision_choice(f"choice_{number}", entry, words)
                for number, entry in enumerate(offered, start=1)
            ]
        elif suggestion:
            choices = [
                _choice(
                    "suggested",
                    words["suggested"],
                    description=review.cut_between_words(suggestion, review.DESCRIPTION_LENGTH),
                    # What the agents read when it is picked: the whole suggestion, never cut.
                    says=words["says"].format(suggestion=suggestion),
                )
            ]
        else:
            choices = []
        choices.append(_choice(review.OTHER_KEY, words["own"], requires_text=True))
        close = ("accept", "accepted") if key in capped else ("dismiss", "dismissed")
        choices.append(_choice(DISMISS_KEY, words[close[0]], says=words[close[1]], keeps=True))
        about = {**_about(entry, CHECK), "suggestion": suggestion or None}
        about["description"] = "\n".join([about["description"], *(notes or {}).get(key, [])])
        questions.append(_question(question["key"], question["prompt"], choices, about))
    return questions


def _decision_choice(key: str, offered: object, words: Mapping[str, str]) -> dict[str, Any]:
    """A choice for one answer the check proposed. One that keeps the documents as they are closes
    the point; one that needs a value of the user asks them to type it. A run saved before the
    choices said which they are holds their words alone, which ask for a change."""
    entry = offered if isinstance(offered, dict) else {"text": offered}
    text = str(entry.get("text") or "")
    label = review.cut_between_words(text, review.CHOICE_LENGTH)
    if entry.get("effect") == "accept":
        return _choice(
            key,
            label,
            description=review.cut_between_words(text, review.DESCRIPTION_LENGTH),
            says=words["decided_as_is"].format(choice=_sentence(text)),
            keeps=True,
        )
    needs = str(entry.get("needs") or "").strip().rstrip(".")
    asks = words["needs"].format(needs=needs) if needs else ""
    # What has to be typed is never what is cut.
    room = max(review.DESCRIPTION_LENGTH - len(asks) - 1, review.CHOICE_LENGTH)
    shown = review.cut_between_words(text, room)
    return _choice(
        key,
        label,
        description=f"{_sentence(shown)} {asks}" if asks else shown,
        says=words["decision"].format(choice=text),
        requires_text=bool(asks),
    )


def _sentence(text: str) -> str:
    return text if text.endswith((".", "!", "?", "…")) else f"{text}."


def typed_value(question: Mapping[str, Any], answer: object) -> str:
    """What the user typed into a choice that asked them for a value, empty for any other
    answer, "write how to fix it" included."""
    if not isinstance(answer, dict):
        return ""
    chosen = {str(key) for key in answer.get("choice_keys") or []} - {review.OTHER_KEY}
    asked = any(
        str(choice["key"]) in chosen and choice.get("requires_text")
        for choice in question.get("choices", [])
    )
    return str(answer.get("text") or "").strip() if asked else ""


def assumption_points(items: Sequence[Mapping[str, Any]], language: str) -> list[dict[str, Any]]:
    """A question for each assumption of the analysis that nobody has confirmed: keep it, or write
    what is true."""
    words = _words(language)
    questions = []
    for entry in sorted(unconfirmed(items), key=lambda item: str(item["key"])):
        content = entry["content"]
        key = str(entry["key"])
        title = str(content.get("title") or key)
        choices = [
            _choice("keep", words["keep"], says=words["kept"], keeps=True),
            _choice(review.OTHER_KEY, words["correct"], requires_text=True),
        ]
        about = {
            **_about(entry, ASSUMPTION),
            "category": None,
            "severity": None,
            "description": str(content.get("statement") or ""),
        }
        prompt = words["assume"].format(title=review.cut_between_words(title, _TITLE_ROOM))
        slug = "assumed_" + "".join(c if c.isalnum() else "_" for c in key.lower())
        questions.append(_question(slug, prompt, choices, about))
    return questions


def unconfirmed(items: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [
        item
        for item in items
        if item["kind"] == "assumption"
        and str(item["content"].get("validation_status")) == "unverified"
    ]


def notes_of(
    issue: Mapping[str, Any],
    language: str,
    changed: Sequence[str],
    answered: Mapping[str, str],
) -> list[str]:
    """What the user should know beside a point: the words it accuses, that what it is about
    changed since it was described (`changed` names those items), and what they already answered
    about its items."""
    words = _words(language)
    found = [
        words["quote"].format(item=target, quote=quote)
        for link in issue.get("links", [])
        if link["link_type"] == "flags"
        for target, quote in (link.get("quotes") or {}).items()
        if quote
    ]
    found += [words["stale"].format(items=", ".join(changed))] if changed else []
    for link in issue.get("links", []):
        if link["link_type"] != "flags":
            continue
        found += [
            words["earlier"].format(item=target, answer=answered[str(target)])
            for target in link["targets"]
            if str(target) in answered
        ]
    return found


def standing_note(  # noqa: PLR0913 - each thing a point can say of where it stands
    language: str,
    *,
    remark: bool,
    repairs: int,
    condition: str = "",
    missing: str | None = None,
    answered: int = 0,
) -> list[str]:
    """Where a point stands: what it takes to pass, what the user's answer left undone, a remark,
    or repaired as often as a run does by itself. `missing` is None for a point the user has not
    answered, else what the check says is still not met, empty when it gave no reason. `answered`
    counts the user's requests to change it, when those are as many as make it block nothing."""
    words = _words(language)
    found = [words["condition"].format(condition=condition)] if condition else []
    if missing is not None:
        found.append(words["missing"].format(note=missing) if missing else words["unmet"])
    if remark:
        found.append(words["remark"])
    if answered:
        found.append(words["twice"].format(count=answered))
    if repairs:
        found.append(words["capped"].format(count=repairs))
    return found


def recheck_question(language: str, changed: int, total: int) -> dict[str, Any]:
    """Whether to check the whole specification again after a big rework. Left alone it is no."""
    words = _words(language)
    choices = [
        _choice("no", words["recheck_no"]),
        _choice(RECHECK_YES, words["recheck_yes"]),
    ]
    prompt = words["recheck"].format(changed=changed, total=total)
    question = _question(RECHECK_KEY, prompt, choices, None)
    question["default_answer"] = {"choice_keys": ["no"], "text": None, "number": None}
    return question


def other_changes(language: str) -> dict[str, Any]:
    return _question(OTHER_CHANGES_KEY, _words(language)["else"], [], None)


def is_answered(answer: object) -> bool:
    """Whether an answer says anything."""
    if not isinstance(answer, dict):
        return False
    return bool(answer.get("choice_keys") or str(answer.get("text") or "").strip())


def keeps(question: Mapping[str, Any], answer: object) -> bool:
    """Whether an answer only keeps something as it is, so that it asks for no change."""
    if not isinstance(answer, dict):
        return False
    chosen = {str(key) for key in answer.get("choice_keys") or []}
    keeping = {str(choice["key"]) for choice in question.get("choices", []) if choice.get("keeps")}
    return bool(chosen) and chosen <= keeping


def changes(
    questions: Sequence[Mapping[str, Any]], answers: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    """The open points that the user asked to have changed."""
    return [
        question
        for question in questions
        if question.get("about")
        and is_answered(answers.get(str(question["key"])))
        and not keeps(question, answers.get(str(question["key"])))
    ]


def kept(
    questions: Sequence[Mapping[str, Any]], answers: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    """The open points that the user closed or confirmed."""
    return [
        question
        for question in questions
        if question.get("about") and keeps(question, answers.get(str(question["key"])))
    ]


def kind_of(about: Mapping[str, Any]) -> str:
    """What a point is about. A review saved before points named it holds issues only."""
    known = str(about.get("kind") or "")
    if known:
        return known
    return CHECK if str(about.get("key", "")).startswith("VAL-") else ANALYSIS


def held(about: Mapping[str, Any]) -> dict[str, Any]:
    """What is kept of a point the user left or closed, to know it when a pass finds it again."""
    return {"title": str(about["title"]), "items": [str(item) for item in about.get("items") or []]}


def is_held(
    kept_points: Mapping[str, Mapping[str, Any]], key: str, title: object, items: Iterable[str]
) -> bool:
    """Whether an issue is one the user left or closed (`kept_points`, by key): by its key, or by
    its title when it is about one of the same items, since a pass that finds a problem again
    keeps its words. The same title about other items is another problem."""
    if key in kept_points:
        return True
    about = {str(item) for item in items}
    return any(
        str(entry["title"]).casefold() == str(title).casefold()
        and (not about or not entry["items"] or bool(about & set(entry["items"])))
        for entry in kept_points.values()
    )


def left_after(
    left: Mapping[str, Mapping[str, Any]],
    questions: Sequence[Mapping[str, Any]],
    answers: Mapping[str, Any],
    *,
    approved: bool,
    general: bool,
) -> dict[str, dict[str, Any]]:
    """The issues of the check that the user has left as they are, by key.

    A point they answer is no longer left. A point they leave empty is, when they answered others,
    approved, or wrote nothing else. General words with no point answered may mean any of them, so
    then none of the points listed is held back."""
    listed = [
        question
        for question in questions
        if question.get("about") and kind_of(question["about"]) == CHECK
    ]
    asked = {str(question["about"]["key"]): held(question["about"]) for question in listed}
    result = {
        key: dict(entry)
        for key, entry in left.items()
        if not is_held(asked, key, entry["title"], entry["items"])
    }
    changed = changes(listed, answers)
    if changed or approved or not general:
        for question in listed:
            if not is_answered(answers.get(str(question["key"]))):
                result[str(question["about"]["key"])] = held(question["about"])
    return result


def not_asked_line(questions: Sequence[str], language: str) -> str:
    """What the review says of the questions that were not asked because each opens a new
    subject: the user decides whether to raise one, and cannot if they never read of it. Empty
    when there is none."""
    if not questions:
        return ""
    words = _words(language)
    line = words["not_asked"].format(question=_sentence(questions[0]))
    if len(questions) > 1:
        line = f"{line} {words['not_asked_more'].format(count=len(questions))}"
    return line


def _words(language: str) -> Mapping[str, str]:
    return _WORDS.get(language, _WORDS["en"])


def _choice(  # noqa: PLR0913 - the fields of a choice, each named where it is given
    key: str,
    label: str,
    *,
    description: str = "",
    says: str = "",
    requires_text: bool = False,
    keeps: bool = False,
) -> dict[str, Any]:
    choice: dict[str, Any] = {"key": key, "label": label, "requires_text": requires_text}
    if description:
        choice["description"] = description
    if says:
        choice["says"] = says
    if keeps:
        choice["keeps"] = True
    return choice


def _question(
    key: str, prompt: str, choices: list[dict[str, Any]], about: dict[str, Any] | None
) -> dict[str, Any]:
    question: dict[str, Any] = {
        "key": key,
        "type": "single_select" if choices else "free_text",
        "prompt": prompt,
        "required": False,
        "choices": choices,
        "min_selected": None,
        "max_selected": None,
        "default_answer": None,
        "source": "agent",
    }
    if about is not None:
        question["about"] = about
    return question


def _about(entry: Mapping[str, Any], kind: str) -> dict[str, Any]:
    """The item a question is about, as the user reads it."""
    content = entry["content"]
    items = [
        str(target)
        for link in entry.get("links", [])
        if link["link_type"] != "supersedes"
        for target in link["targets"]
    ]
    return {
        "key": str(entry["key"]),
        "kind": kind,
        "category": content.get("category"),
        "severity": content.get("severity"),
        "title": str(content.get("title") or entry["key"]),
        "description": str(content.get("description") or ""),
        "suggestion": None,
        "items": list(dict.fromkeys(items)),
    }


def _urgency(entry: Mapping[str, Any]) -> tuple[int, str]:
    return _RANK.get(str(entry["content"].get("severity")), 1), str(entry["key"])
