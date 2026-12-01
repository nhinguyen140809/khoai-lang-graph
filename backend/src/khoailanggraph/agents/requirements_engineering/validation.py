"""The checks of a validation pass: the same list every pass, and the ones the code makes itself.

A validator that chose its own checks looked at different things in each pass: the first pass of a
run missed a contradiction that the second found in words that had not changed, so the report of a
rework looked worse than the one before it while the document had got better. Here the list is
fixed. The model judges every check of `MODEL_CHECKS`, one result each; the code makes the checks of
`CODE_CHECKS` from the items and their links, because a count of links is a fact and not a matter of
judgment, and a model that is asked to count them may miss one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.agents.requirements_engineering.ports import ItemRecord


@dataclass(frozen=True)
class Check:
    """One check of a validation pass: its id, and the words the report shows for it."""

    id: str
    text: str
    what: str = ""


# The checks the model judges. Each one says what a reader signing the document needs; every pass
# makes all of them, in this order.
MODEL_CHECKS: tuple[Check, ...] = (
    Check(
        "C01",
        "Every requirement has acceptance criteria a tester can run",
        "each criterion names an observable outcome and, where it limits something, the number",
    ),
    Check(
        "C02",
        "Every non-functional requirement has a fit criterion with a number and a quality category",
    ),
    Check("C03", "Every requirement has a rationale and a verification method"),
    Check(
        "C04",
        "No two requirements contradict each other",
        "read the requirements in pairs: two rules that cannot both hold for one case are a "
        "contradiction, also when each one alone is clear",
    ),
    Check(
        "C05",
        "Every term a requirement or a story rests on is defined in the specification",
    ),
    Check("C06", "No word is used for two different things"),
    Check(
        "C07",
        "Every part of the idea is covered by a requirement or stated out of scope",
        "go through the idea sentence by sentence: each thing it asks for is a requirement, or "
        "the scope says it is left out; a part that <decisions> shows the user asked to leave "
        "out is not missing",
    ),
    Check(
        "C08",
        "Every number a requirement sets comes from a source, or is named as a decision for the "
        "user",
        "a limit the author chose because no one gave one is a decision the user has to take; a "
        "number the user picked or wrote in <decisions> has a source",
    ),
    Check(
        "C09",
        "The acceptance criteria of each story make the criteria of its requirement measurable",
    ),
    Check("C10", "The open issues of the analysis are named and judged"),
    Check(
        "C11",
        "What a requirement asked for before it was replaced or rewritten is still asked for, "
        "or changed on purpose",
        "compare each entry of <replaced> with the requirement that stands in its place: every "
        "behaviour and limit it asked for is still asked for, under the same conditions, unless "
        "an answer in <decisions>, the scope or an issue of the last pass called for the change; "
        "an entry with withdrawn_by_the_user needs nothing in its place; passed when <replaced> "
        "holds none",
    ),
)

# The checks the code makes from the items and their links.
CODE_CHECKS: tuple[Check, ...] = (
    Check("T01", "Every requirement is implemented by at least one story"),
    Check("T02", "Every story implements at least one requirement of the specification"),
    Check(
        "T03",
        "Every requirement is derived from the analysis, not only from other requirements",
    ),
    Check("T04", "No story or epic points at a requirement that was replaced"),
    Check("T05", "Every requirement can be tested"),
    Check("T06", "Every epic holds at least one user story"),
)

ALL_CHECKS: tuple[Check, ...] = MODEL_CHECKS + CODE_CHECKS

# The checks about stories. The check of the specification, made before the user reviews it, leaves
# them out: no backlog is written yet.
BACKLOG_CHECKS = frozenset({"C09", "T01", "T02", "T04", "T06"})
# The categories of the issues that the backlog manager can fix without touching a specification
# the user approved.
BACKLOG_CATEGORIES = frozenset({"backlog", "traceability"})
# The title of the report of the check of the specification. It is no verdict on a run.
SPEC_CHECK_TITLE = "Specification check"


def checks_of(checks: Sequence[Check], *, backlog: bool) -> list[Check]:
    """The checks of a pass: all of them, or without a backlog those that need none."""
    return [check for check in checks if backlog or check.id not in BACKLOG_CHECKS]


def checklist_lines(*, backlog: bool = True) -> str:
    """The checks the model judges, one line each, as the prompt shows them."""
    lines = []
    for check in checks_of(MODEL_CHECKS, backlog=backlog):
        line = f"{check.id}: {check.text}"
        if check.what:
            line += f" ({check.what})"
        lines.append(line)
    return "\n".join(lines)


@dataclass(frozen=True)
class Finding:
    """What a check of the code found wrong: the check, the item and why."""

    check: str
    key: str
    title: str
    description: str
    suggestion: str
    category: str = "traceability"
    severity: str = "high"


def _targets(item: ItemRecord, link_type: str) -> list[str]:
    return [
        str(target)
        for link in item["links"]
        if link["link_type"] == link_type
        for target in link["targets"]
    ]


def trace_findings(
    spec_items: Sequence[ItemRecord],
    backlog_items: Sequence[ItemRecord],
    analysis_keys: set[str],
) -> list[Finding]:
    """The checks T01 to T04 and T06, read off the live items, their `derived_from` links and the
    epics of the stories: a requirement no story implements, a story that implements no requirement
    of the specification, a requirement that comes from no analysis item, a link to a requirement
    that was replaced, and an epic that holds no story."""
    live = {str(item["key"]): item for item in spec_items}
    implemented: set[str] = set()
    findings: list[Finding] = []
    for story in backlog_items:
        targets = _targets(story, "derived_from")
        implemented.update(target for target in targets if target in live)
        stale = [target for target in targets if target not in live]
        key = str(story["key"])
        title = str(story["content"].get("title") or key)
        if stale:
            findings.append(
                Finding(
                    "T04",
                    key,
                    f"{key} points at a requirement that is not in the specification",
                    f"{key} '{title}' is derived from {', '.join(stale)}, which the specification "
                    "no longer holds.",
                    "Derive the item from the requirement that replaced it.",
                )
            )
        if not any(target in live for target in targets):
            findings.append(
                Finding(
                    "T02",
                    key,
                    f"{key} implements no requirement",
                    f"{key} '{title}' names no requirement of the specification that it "
                    "implements.",
                    "Name the requirement the item implements, or take the item out.",
                )
            )
    for key, requirement in live.items():
        title = str(requirement["content"].get("title") or key)
        if key not in implemented:
            findings.append(
                Finding(
                    "T01",
                    key,
                    f"No story implements {key}",
                    f"{key} '{title}' is implemented by no story of the backlog, so the work to "
                    "build it is not planned.",
                    "Write the story that implements it, or say in the specification why it is "
                    "not built.",
                )
            )
        # A requirement the user wrote has them as its source.
        if requirement.get("by_user") != "added" and not any(
            target in analysis_keys for target in _targets(requirement, "derived_from")
        ):
            findings.append(
                Finding(
                    "T03",
                    key,
                    f"{key} comes from no analysis item",
                    f"{key} '{title}' is derived from no analyzed requirement, so no stakeholder "
                    "need stands behind it.",
                    "Derive it from the analyzed requirement it states, or take it out.",
                    category="specification",
                )
            )
    for epic in epics_without_story(backlog_items):
        key = str(epic["key"])
        title = str(epic["content"].get("title") or key)
        findings.append(
            Finding(
                "T06",
                key,
                f"{key} holds no user story",
                f"{key} '{title}' is an epic that no user story belongs to, so it groups no work.",
                "Put the stories that serve its goal in it, or take the epic out.",
                category="backlog",
                severity="medium",
            )
        )
    return findings


def epics_without_story(backlog_items: Sequence[ItemRecord]) -> list[ItemRecord]:
    """The epics among the live items of a backlog that no user story belongs to."""
    held = {
        str(item.get("parent"))
        for item in backlog_items
        if item["content"].get("item_type") == "user_story"
    }
    return [
        item
        for item in backlog_items
        if item["content"].get("item_type") == "epic" and str(item["key"]) not in held
    ]


def check_results(
    model_results: dict[str, tuple[str, str]],
    findings: Sequence[Finding],
    untestable: int,
    *,
    backlog: bool = True,
) -> list[dict[str, str]]:
    """Every check of the pass with its result, in the fixed order: the model's results for its
    checks, and for the checks of the code what the code found. A check the model left out is
    `failed`: a check that was not made is never a pass."""
    rows: list[dict[str, str]] = []
    for check in checks_of(MODEL_CHECKS, backlog=backlog):
        result, note = model_results.get(
            check.id, ("failed", "The validator did not report this check, so it was not made.")
        )
        rows.append({"check": check.text, "result": result, "note": note})
    by_check: dict[str, list[str]] = {}
    for finding in findings:
        by_check.setdefault(finding.check, []).append(finding.key)
    for check in checks_of(CODE_CHECKS, backlog=backlog):
        keys = by_check.get(check.id, [])
        if check.id == "T05":
            failed = untestable
            note = (
                f"{failed} requirement(s) have no acceptance criterion, or no fit criterion for a "
                "quality."
                if failed
                else "Every requirement has an acceptance criterion, and every quality a fit "
                "criterion."
            )
        else:
            failed = len(keys)
            note = f"Found in {', '.join(sorted(set(keys)))}." if keys else "Checked on every item."
        rows.append({"check": check.text, "result": "failed" if failed else "passed", "note": note})
    return rows


# The titles the checks of the code give their issues, so that a later pass knows an issue of the
# code from one of the model: the code settles its own, by finding it again or not.
_CODE_TITLE = re.compile(
    r"^(No story implements \S+"
    r"|\S+ points at a requirement that is not in the specification"
    r"|\S+ implements no requirement"
    r"|\S+ comes from no analysis item"
    r"|\S+ holds no user story"
    r"|\S+ cannot be tested"
    r"|Check not passed: .+)$"
)


def is_bare_epic_title(title: str) -> bool:
    """Whether an issue with this title is the code's finding of an epic that holds no story."""
    return title.endswith(" holds no user story") and is_code_title(title)


def is_code_title(title: str) -> bool:
    """Whether an issue with this title was raised by the code: a finding of a check of the code,
    or a check of the list that failed with nothing to act on."""
    return bool(_CODE_TITLE.match(title))
