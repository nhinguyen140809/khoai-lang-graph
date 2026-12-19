"""The runs feature (models registered via api.models_registry)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy import Engine

__all__ = ["recover_runs"]


def recover_runs(engine: Engine) -> list[UUID]:
    """See `recovery.recover_runs`."""
    # Loaded when it is called: the features that the walk of a run writes with import the models
    # of this one, and would find it half loaded.
    from khoailanggraph.features.runs import recovery  # noqa: PLC0415

    return recovery.recover_runs(engine)
