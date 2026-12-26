"""Deleting stored files with a job of the worker."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from khoailanggraph.shared.files.file_deletion import FileDeletionHandler
from khoailanggraph.shared.files.file_storage import FileStorage
from khoailanggraph.shared.jobs import Claim, JobKind

if TYPE_CHECKING:
    from pathlib import Path

DELETION = JobKind("delete_files")


def _claim(*keys: str) -> Claim:
    return Claim(uuid4(), DELETION, {"keys": list(keys)}, attempt=1, failures=0)


async def test_the_files_of_a_job_are_deleted_and_the_others_stay(tmp_path: Path) -> None:
    storage = FileStorage(tmp_path)
    gone, other = await storage.save(b"gone"), await storage.save(b"other")

    FileDeletionHandler(storage).run(_claim(gone))

    assert (storage.path_of(gone), storage.path_of(other) is not None) == (None, True)


async def test_a_second_attempt_finishes_after_a_first_one_that_stopped_halfway(
    tmp_path: Path,
) -> None:
    storage = FileStorage(tmp_path)
    first, second = await storage.save(b"first"), await storage.save(b"second")
    handler = FileDeletionHandler(storage)
    handler.run(_claim(first))

    handler.run(_claim(first, second))

    assert (storage.path_of(first), storage.path_of(second)) == (None, None)
