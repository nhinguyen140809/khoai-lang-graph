"""The rules of the trace links that hold without a database."""

from __future__ import annotations

from uuid import UUID, uuid4

from khoailanggraph.modules.trace_links.domain.trace_link import TraceLink, live_links_in_order
from khoailanggraph.shared.kernel.aggregate_ids import ItemId
from khoailanggraph.shared.kernel.workflow_kinds import LinkType


def _link(source: ItemId, target: ItemId, link_type: str, link_id: UUID | None = None) -> TraceLink:
    return TraceLink(
        id=str(link_id or uuid4()),
        source_item_id=source,
        target_item_id=target,
        link_type=LinkType(link_type),
        target_version=1,
    )


def test_a_link_with_an_end_that_is_not_live_is_left_out() -> None:
    live, deleted = ItemId(uuid4()), ItemId(uuid4())
    kept = _link(live, live, "derived_from")

    found = live_links_in_order(
        [kept, _link(live, deleted, "derived_from"), _link(deleted, live, "derived_from")],
        {live: "FR-1"},
    )

    assert found == [kept]


def test_links_come_by_source_key_then_type_then_target_key_then_id() -> None:
    story, requirement, need = ItemId(uuid4()), ItemId(uuid4()), ItemId(uuid4())
    keys = {story: "US-1", requirement: "FR-1", need: "NEED-1"}
    first_id, second_id = sorted([uuid4(), uuid4()])
    later_type = _link(story, need, "evidenced_by")
    later_target = _link(story, requirement, "derived_from", second_id)
    earlier_id = _link(story, requirement, "derived_from", first_id)
    earlier_source = _link(requirement, need, "derived_from")

    found = live_links_in_order([later_type, later_target, earlier_id, earlier_source], keys)

    assert found == [earlier_source, earlier_id, later_target, later_type]
