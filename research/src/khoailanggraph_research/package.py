"""The package of a run: the common form of the output of every method.

A package holds the requirements and the user stories of one run, with the personas and the
interviews when the method has them. It holds nothing that names the method.
"""

from __future__ import annotations

import re
from typing import Any

METHOD_WORDS = re.compile(r"khoai\s*lang\s*graph|metagpt|iredev|\bmare\b|\bquare\b", re.I)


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


def package_of(record: dict[str, Any]) -> dict[str, Any]:
    """The package of any record: a baseline stores it, the workflow has it in its artifacts."""
    return record.get("package") or package_of_workflow(record)


def run_name(record: dict[str, Any]) -> str:
    return f"{record['method']}-{record['scenario']}-r{record['repeat']}"


def _clean(text: Any) -> str:
    return METHOD_WORDS.sub("the system", str(text or "")).strip()


def _lines(value: Any) -> str:
    return "; ".join(map(_clean, value)) if isinstance(value, list) else _clean(value)


def render(code: str, brief: str, package: dict[str, Any]) -> str:
    out = [f"# Package {code}", "", "## Scenario", "", brief, "", "## Requirements", ""]
    for number, item in enumerate(package["requirements"], 1):
        heading = f"### R{number}. {_clean(item['title'])}".rstrip(". ")
        out += [heading, "", _clean(item["statement"]), ""]
        out += [f"- Type: {item['type']}"] if item["type"] else []
        out += [f"- Priority: {item['priority']}"]
        out += [f"- Criterion: {_clean(line)}" for line in item["acceptance_criteria"]]
        out.append("")
    out += ["## User stories", ""]
    for number, item in enumerate(package["stories"], 1):
        out += [
            f"### U{number}. {_clean(item['title'])}",
            "",
            f"As {_clean(item['as_a'])}, I want {_clean(item['i_want'])}, "
            f"so that {_clean(item['so_that'])}.",
            "",
            f"- Priority: {item['priority']}",
        ]
        out += [f"- Criterion: {_clean(line)}" for line in item["acceptance_criteria"]]
        out.append("")
    if package["personas"]:
        out += ["## Personas", ""]
        for number, persona in enumerate(package["personas"], 1):
            out += [f"### P{number}. {_clean(persona['name'])}", ""]
            for name, value in persona.items():
                label = name.replace("_", " ").capitalize()
                if name == "evidence" and value:
                    out += [f"- {label}:", *(f'    - "{_clean(quote)}"' for quote in value)]
                elif name != "name" and value:
                    out.append(f"- {label}: {_lines(value)}")
            out.append("")
    if package["interviews"]:
        out += ["## Interviews", ""]
        for title, messages in package["interviews"].items():
            out += [f"### {_clean(title)}", ""]
            for message in messages:
                out += [f"**{message['speaker']}:** {_clean(message['content'])}", ""]
    return "\n".join(out)
