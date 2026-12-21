"""Loops of links: a link of a type that may not loop is refused when it closes one."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import definition_rules
from khoailanggraph.domain import links as link_rules
from khoailanggraph.domain.entries import LinkType
from khoailanggraph.features.artifacts.models import TraceLinkRow

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.orm import Session


def closes_loop(session: Session, project_id: UUID, link: tuple[str, str, str]) -> bool:
    """Whether a new link `(source, target, link_type)` closes a loop among the live links of the
    project, for a link type that may not loop."""
    link_type = LinkType(link[2])
    if not link_rules.is_acyclic(link_type, definition_rules().link_types):
        return False
    rows = [
        (str(row.source_item_id), str(row.target_item_id), str(row.link_type))
        for row in session.scalars(
            select(TraceLinkRow).where(
                TraceLinkRow.project_id == project_id,
                TraceLinkRow.link_type == link_type,
                TraceLinkRow.deleted_at.is_(None),
            )
        )
    ]
    return link_rules.has_cycle([*rows, link], link_type)
