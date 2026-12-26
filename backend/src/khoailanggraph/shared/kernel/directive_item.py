"""An item that a directive refers to: the workflow issues a directive, and the runs keep it."""

from __future__ import annotations

from typing import TypedDict

from khoailanggraph.shared.kernel.directive_item_role import (  # noqa: TC001 - a TypedDict reads its annotations at run time
    DirectiveItemRole,
)


class DirectiveItem(TypedDict):
    """An item a directive refers to, and what it is to the directive."""

    item_id: str
    role: DirectiveItemRole
