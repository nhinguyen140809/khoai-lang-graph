"""Files kept in one directory under keys that nobody has to choose."""

from __future__ import annotations

from typing import TYPE_CHECKING

from anyio import to_thread

from khoailanggraph.shared.ids.random_ids import new_id

if TYPE_CHECKING:
    from pathlib import Path


class FileStorage:
    """The files of one directory, which is created with the first of them."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    async def save(self, content: bytes) -> str:
        """Keep the content as a new file and return its key."""
        key = f"{new_id()}.bin"
        await to_thread.run_sync(self._write, key, content)
        return key

    async def delete(self, key: str) -> None:
        """Drop the file of a key; a key whose file is gone already is no error."""
        await to_thread.run_sync(self.remove, key)

    def read(self, key: str) -> bytes:
        """The content of the file of a key, for a caller that does not await."""
        return (self._directory / key).read_bytes()

    def path_of(self, key: str) -> Path | None:
        """Where the file of a key is, or None when it is gone."""
        path = self._directory / key
        return path if path.is_file() else None

    def remove(self, key: str) -> None:
        """Drop the file of a key without awaiting; a key whose file is gone already is no error."""
        (self._directory / key).unlink(missing_ok=True)

    def _write(self, key: str, content: bytes) -> None:
        self._directory.mkdir(parents=True, exist_ok=True)
        (self._directory / key).write_bytes(content)
