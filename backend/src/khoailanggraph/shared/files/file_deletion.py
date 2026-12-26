"""Deleting stored files after the commit that dropped the rows which named them.

The deletion is a job that the caller enqueues in the transaction of the rows, so that the files
go only if the rows went, and a worker does it after the commit, as often as it takes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from khoailanggraph.shared.jobs import JobHandler

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from khoailanggraph.shared.files.file_storage import FileStorage
    from khoailanggraph.shared.jobs import Claim

logger = structlog.get_logger(__name__)

_KEYS_FIELD = "keys"


def file_deletion_payload(keys: Collection[str]) -> dict[str, object]:
    """The payload of the job that deletes the files of the keys, for `enqueue`."""
    return {_KEYS_FIELD: sorted(keys)}


class FileDeletionHandler(JobHandler):
    """Deletes the files that a job names, from the one storage that it was built over."""

    def __init__(self, storage: FileStorage) -> None:
        self._storage = storage

    def run(self, claim: Claim) -> None:
        """Delete each file; a file that is gone already is no error, so a second attempt after a
        partial one finishes the rest."""
        for key in _keys_of(claim.payload):
            self._storage.remove(key)

    def gave_up(self, claim: Claim, error: str) -> None:  # noqa: PLR6301 - the interface of a job handler
        """Say which files stay: nothing awaits the result of a deletion."""
        logger.error("stored files were not deleted", keys=_keys_of(claim.payload), error=error)


def _keys_of(payload: Mapping[str, object]) -> list[str]:
    keys = payload[_KEYS_FIELD]
    if not isinstance(keys, list):
        msg = f"the keys of a file deletion are a list, not {type(keys).__name__}"
        raise TypeError(msg)
    return [str(key) for key in keys]
