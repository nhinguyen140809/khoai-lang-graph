"""The ranking of the item search on the items of two projects of the evals of 2026-12-28: for
nearly every query, an item that it is meant to find is among the first three results. The queries
are written as an agent or a user would search for a topic, mostly in other words than the title
of the item. The weights of the fields and of a match without accents are tuned on these."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
from khoailanggraph.modules.artifacts.domain.item_search import ItemSearchQuery, searchable_text_of
from khoailanggraph.modules.artifacts.infrastructure.keyword_item_ranker import KeywordItemRanker
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

# The items of each project, as `kind`, `key` and `content`; the whole text of a source is left
# out, since the search does not read it.
_ITEMS_FILE = Path(__file__).parent / "labeled_queries" / "eval_project_items.json"
_TOP = 3
_MIN_FOUND = 18


@dataclass(frozen=True)
class _LabeledQuery:
    project: str
    query: str
    # Any of these items is a right answer: the documents repeat a requirement in several kinds.
    expected_keys: frozenset[str]
    kinds: frozenset[str] | None = None


_QUERIES = (
    _LabeledQuery(
        "food-bank", "count no connection", frozenset({"REQ-012"}), frozenset({"spec_requirement"})
    ),
    _LabeledQuery(
        "food-bank", "packer use-by", frozenset({"REQ-021", "AR-018", "US-024", "LN-005"})
    ),
    _LabeledQuery(
        "food-bank", "short notice cover", frozenset({"VAL-003"}), frozenset({"validation_issue"})
    ),
    _LabeledQuery("food-bank", "trustees", frozenset({"ASM-004"})),
    _LabeledQuery(
        "food-bank", '"called away"', frozenset({"REQ-013", "AR-011", "RAW-014", "US-016"})
    ),
    _LabeledQuery("food-bank", "Marcus", frozenset({"PER-002"}), frozenset({"persona"})),
    _LabeledQuery(
        "food-bank",
        "paper sheet phones",
        frozenset({"REQ-003"}),
        frozenset({"spec_requirement"}),
    ),
    _LabeledQuery(
        "food-bank", "handed back table", frozenset({"REQ-025", "AR-021", "US-028", "RAW-022"})
    ),
    _LabeledQuery(
        "food-bank", "expiry", frozenset({"OBS-008"}), frozenset({"stakeholder_observation"})
    ),
    _LabeledQuery(
        "food-bank", "week ahead late changes", frozenset({"CONF-001"}), frozenset({"conflict"})
    ),
    _LabeledQuery(
        "vet-clinic", "bloods history", frozenset({"REQ-017"}), frozenset({"spec_requirement"})
    ),
    _LabeledQuery(
        "vet-clinic",
        "reminder day before",
        frozenset({"REQ-008", "AR-008", "US-020", "US-039", "RAW-016", "RAW-013"}),
    ),
    _LabeledQuery(
        "vet-clinic", "urgent defined", frozenset({"VAL-013"}), frozenset({"validation_issue"})
    ),
    _LabeledQuery("vet-clinic", "mobile number", frozenset({"ASM-006"})),
    _LabeledQuery(
        "vet-clinic", "anaesthesia", frozenset({"REQ-022"}), frozenset({"spec_requirement"})
    ),
    _LabeledQuery(
        "vet-clinic",
        "operating room front desk",
        frozenset({"US-033", "US-046"}),
        frozenset({"backlog_item"}),
    ),
    _LabeledQuery("vet-clinic", "procedure block", frozenset({"PER-003"}), frozenset({"persona"})),
    _LabeledQuery(
        "vet-clinic",
        "survey text phone calls",
        frozenset({"OBS-011"}),
        frozenset({"stakeholder_observation"}),
    ),
    _LabeledQuery(
        "vet-clinic", "usual vet", frozenset({"AMB-015"}), frozenset({"ambiguity_issue"})
    ),
    _LabeledQuery("vet-clinic", "walked out", frozenset({"RAW-005"})),
)


def _projects() -> dict[str, list[ItemEntry]]:
    stored = json.loads(_ITEMS_FILE.read_text(encoding="utf-8"))
    projects = {}
    for name, items in stored.items():
        project_id, artifact_id = ProjectId(uuid4()), ArtifactId(uuid4())
        entries = [
            ItemEntry(
                ItemId(uuid4()),
                project_id,
                artifact_id,
                ItemKind(item["kind"]),
                item["key"],
                item["content"],
            )
            for item in items
        ]
        projects[name] = sorted(entries, key=lambda entry: entry.key)
    return projects


def _top_keys(items: list[ItemEntry], labeled: _LabeledQuery) -> list[str]:
    kinds = None if labeled.kinds is None else frozenset(ItemKind(kind) for kind in labeled.kinds)
    query = ItemSearchQuery(text=labeled.query, kinds=kinds)
    searched = [item for item in items if query.searches(item.kind)]
    keys = {item.id: item.key for item in searched}
    ranked = KeywordItemRanker().rank(
        [searchable_text_of(item) for item in searched], query, max_excerpt_chars=None
    )
    return [keys[match.item_id] for match in ranked[:_TOP]]


def test_an_expected_item_is_among_the_first_three_for_nearly_every_query() -> None:
    projects = _projects()

    missed = [
        (labeled.query, top)
        for labeled in _QUERIES
        if not labeled.expected_keys & set(top := _top_keys(projects[labeled.project], labeled))
    ]

    assert len(_QUERIES) - len(missed) >= _MIN_FOUND, missed
