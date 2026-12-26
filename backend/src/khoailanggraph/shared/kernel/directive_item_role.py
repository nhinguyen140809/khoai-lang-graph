"""What an item is to the directive that refers to it."""

from enum import StrEnum


class DirectiveItemRole(StrEnum):
    """What an item is to the directive that refers to it."""

    # The directive asks for work on the item: an open issue to resolve, or the item that a
    # message of the user is about.
    ABOUT = "about"
    # The directive asks the persona of the item to be interviewed again.
    ADDRESSED_TO = "addressed_to"
