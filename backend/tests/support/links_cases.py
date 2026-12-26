"""Cases of the link rules of `domain/links.py`: which pairs of kinds a link type joins, and
which chains of links close a loop.

The expected values follow the table of link types of the data shape and the rule that no
entry is derived from itself or depends on itself, not what the code returns today.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PairCase:
    name: str
    link_type: str
    source_kind: str
    target_kind: str
    allowed: bool
    pending: str | None = None


@dataclass(frozen=True)
class CycleCase:
    name: str
    links: tuple[tuple[str, str, str], ...]
    link_type: str
    loops: bool
    pending: str | None = None


PAIR_CASES = [
    PairCase(
        "a raw requirement is evidenced by a message",
        "evidenced_by",
        "raw_requirement",
        "interview_message",
        allowed=True,
    ),
    PairCase(
        "a message is not evidenced by a raw requirement",
        "evidenced_by",
        "interview_message",
        "raw_requirement",
        allowed=False,
    ),
    PairCase(
        "a requirement supersedes a requirement",
        "supersedes",
        "spec_requirement",
        "spec_requirement",
        allowed=True,
    ),
    PairCase(
        "a requirement does not supersede a section",
        "supersedes",
        "spec_requirement",
        "section",
        allowed=False,
    ),
    PairCase(
        "any kind supersedes its own kind",
        "supersedes",
        "persona",
        "persona",
        allowed=True,
    ),
    PairCase(
        "an issue flags a requirement",
        "flags",
        "validation_issue",
        "spec_requirement",
        allowed=True,
    ),
    PairCase(
        "an issue flags any kind",
        "flags",
        "validation_issue",
        "persona",
        allowed=True,
    ),
    PairCase(
        "a story is derived from a requirement of the specification",
        "derived_from",
        "backlog_item",
        "spec_requirement",
        allowed=True,
    ),
    PairCase(
        "a story is not derived from an analyzed requirement directly",
        "derived_from",
        "backlog_item",
        "analyzed_requirement",
        allowed=False,
    ),
    PairCase(
        "a requirement depends on a requirement",
        "depends_on",
        "spec_requirement",
        "spec_requirement",
        allowed=True,
    ),
    PairCase(
        "a requirement does not depend on a story",
        "depends_on",
        "spec_requirement",
        "backlog_item",
        allowed=False,
    ),
]

CYCLE_CASES = [
    CycleCase(
        "three items derived from each other in a ring",
        (
            ("AR-001", "RAW-001", "derived_from"),
            ("REQ-001", "AR-001", "derived_from"),
            ("RAW-001", "REQ-001", "derived_from"),
        ),
        "derived_from",
        loops=True,
    ),
    CycleCase(
        "a chain of derivations that ends",
        (
            ("AR-001", "RAW-001", "derived_from"),
            ("REQ-001", "AR-001", "derived_from"),
        ),
        "derived_from",
        loops=False,
    ),
    CycleCase(
        "two requirements that depend on each other",
        (("REQ-001", "REQ-002", "depends_on"), ("REQ-002", "REQ-001", "depends_on")),
        "depends_on",
        loops=True,
    ),
    CycleCase(
        "a replacement that replaces what replaced it",
        (("REQ-002", "REQ-001", "supersedes"), ("REQ-001", "REQ-002", "supersedes")),
        "supersedes",
        loops=True,
    ),
    CycleCase(
        "an item that depends on itself",
        (("REQ-001", "REQ-001", "depends_on"),),
        "depends_on",
        loops=True,
    ),
    CycleCase(
        "a ring made of links of two types is no loop of either",
        (("REQ-001", "REQ-002", "depends_on"), ("REQ-002", "REQ-001", "supersedes")),
        "depends_on",
        loops=False,
    ),
    CycleCase(
        "a diamond of dependencies is no loop",
        (
            ("REQ-001", "REQ-002", "depends_on"),
            ("REQ-001", "REQ-003", "depends_on"),
            ("REQ-002", "REQ-004", "depends_on"),
            ("REQ-003", "REQ-004", "depends_on"),
        ),
        "depends_on",
        loops=False,
    ),
]
