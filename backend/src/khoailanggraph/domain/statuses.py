"""The closed sets of states of the artifacts and the items, which stay here until the artifacts
own their entities.

A set the workflow definition owns (kinds, roles, link types) is not here: the definition
lists it.
"""

from __future__ import annotations

from enum import StrEnum


class ChangeReason(StrEnum):
    """Why a new version of an artifact or an item was written."""

    GENERATED = "generated"
    USER_EDIT = "user_edit"
    REWORK = "rework"
    REVIEWED = "reviewed"
    RESTORED = "restored"
    DELETED = "deleted"


class ReviewStatus(StrEnum):
    """Where an artifact or an item stands in the review of the user."""

    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"
