"""Moments in UTC, and storage that keeps times without a time zone."""

from __future__ import annotations

from datetime import UTC, datetime


def assume_utc(moment: datetime) -> datetime:
    """A naive moment marked as UTC, as a column without a time zone returns it; an aware moment
    unchanged."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment


def assume_utc_or_none(moment: datetime | None) -> datetime | None:
    """`assume_utc` of a moment that may be missing."""
    return None if moment is None else assume_utc(moment)


def to_naive_utc(moment: datetime) -> datetime:
    """A moment in UTC without its time zone, the form that a column without a time zone
    compares it in."""
    return moment.astimezone(UTC).replace(tzinfo=None)
