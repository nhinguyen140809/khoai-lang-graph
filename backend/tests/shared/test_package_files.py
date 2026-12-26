"""How a file that a package ships is read."""

from __future__ import annotations

from khoailanggraph.shared.files.package_files import package_file_bytes


def test_a_file_of_the_package_is_read_and_a_missing_one_gives_none() -> None:
    assert package_file_bytes("khoailanggraph", "py.typed") == b""
    assert package_file_bytes("khoailanggraph", "no-such-file.json") is None
