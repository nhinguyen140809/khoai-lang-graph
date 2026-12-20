"""The package of a run: the common form of the output of every method.

A package holds the requirements and the user stories of one run, with the personas and the
interviews when the method has them. It holds nothing that names the method.
"""

from __future__ import annotations

from typing import Any


def _current(record: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [
        item
        for item in record["items"]
        if item["kind"] == kind and item["review_status"] != "superseded"
    ]


def _criteria(values: Any) -> list[str]:
    """Acceptance criteria as lines, whether they are text or given/when/then objects."""
    lines = []
    for value in values or []:
        if isinstance(value, str):
            lines.append(value)
        elif {"given", "when", "then"} <= value.keys():
            lines.append(f"Given {value['given']}, when {value['when']}, then {value['then']}")
        else:
            lines.append(" ".join(str(part) for part in value.values() if part))
    return lines


def _persona(content: dict[str, Any]) -> dict[str, Any]:
    fields = (
        "name",
        "stakeholder_type",
        "occupation",
        "age_range",
        "background",
        "typical_day",
        "goals",
        "constraints",
        "priorities",
        "concerns",
        "behavioral_tendencies",
    )
    evidence = [
        entry["quote"] if isinstance(entry, dict) else str(entry)
        for entry in content.get("evidence") or []
    ]
    return {**{name: content.get(name) for name in fields}, "evidence": evidence}


def package_of_workflow(record: dict[str, Any]) -> dict[str, Any]:
    """The package of a record of the workflow, from its artifacts."""
    requirements = [
        {
            "title": item["content"].get("title"),
            "statement": item["content"].get("statement"),
            "type": item["content"].get("type"),
            "priority": item["content"].get("priority"),
            "acceptance_criteria": _criteria(item["content"].get("acceptance_criteria")),
        }
        for item in _current(record, "spec_requirement")
    ]
    stories = [
        {
            "title": item["content"].get("title"),
            "as_a": item["content"].get("as_a"),
            "i_want": item["content"].get("i_want"),
            "so_that": item["content"].get("so_that"),
            "priority": item["content"].get("priority"),
            "acceptance_criteria": _criteria(item["content"].get("acceptance_criteria")),
        }
        for item in _current(record, "backlog_item")
        if item["content"].get("item_type") != "epic"
    ]
    names = {
        artifact["artifact_id"]: artifact["title"]
        for artifact in record["artifacts"]
        if artifact["kind"] == "interview_transcript"
    }
    # The personas are numbered in the package, so their keys never reach a rater.
    labels = {
        item["key"]: f"P{number}" for number, item in enumerate(_current(record, "persona"), 1)
    }
    transcripts: dict[str, list[dict[str, str]]] = {}
    for item in _current(record, "interview_message"):
        transcripts.setdefault(names[item["artifact_id"]], []).append(
            {
                "speaker": labels.get(
                    item["content"].get("speaker"), item["content"].get("speaker")
                ),
                "content": item["content"].get("content"),
            }
        )
    return {
        "requirements": requirements,
        "stories": stories,
        "personas": [_persona(item["content"]) for item in _current(record, "persona")],
        "interviews": transcripts,
    }
