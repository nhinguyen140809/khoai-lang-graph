"""The names of the kinds of artifacts and items and of the link types. The workflow definition
lists their values; every other place only names one."""

from __future__ import annotations

from typing import NewType

ArtifactKind = NewType("ArtifactKind", str)
ItemKind = NewType("ItemKind", str)
LinkType = NewType("LinkType", str)

# The kind of an entry of a project: an artifact or an item.
type EntryKind = ArtifactKind | ItemKind
