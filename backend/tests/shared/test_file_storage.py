"""The files kept under keys in one directory."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.files.file_storage import FileStorage

if TYPE_CHECKING:
    from pathlib import Path


async def test_a_saved_file_is_found_again_by_its_key(tmp_path: Path) -> None:
    storage = FileStorage(tmp_path / "not" / "there yet")

    key = await storage.save(b"content")

    path = storage.path_of(key)
    assert path is not None
    assert path.read_bytes() == b"content"


async def test_two_files_with_the_same_content_have_keys_of_their_own(tmp_path: Path) -> None:
    storage = FileStorage(tmp_path)

    assert await storage.save(b"same") != await storage.save(b"same")


def test_a_file_that_is_gone_has_no_path(tmp_path: Path) -> None:
    assert FileStorage(tmp_path).path_of("missing.bin") is None
