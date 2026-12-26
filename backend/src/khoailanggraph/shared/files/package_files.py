"""The files that a Python package ships beside its code."""

from __future__ import annotations

from importlib import resources


def package_file_bytes(package: str, name: str) -> bytes | None:
    """The bytes of a file of the package; None when the package has no such file."""
    try:
        return (resources.files(package) / name).read_bytes()
    except FileNotFoundError:
        return None
