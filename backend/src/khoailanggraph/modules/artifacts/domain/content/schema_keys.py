"""The keys that a content schema adds to JSON Schema, to say how a kind is shown and which value
list a field takes its values from. The code reads them by these names only."""

from __future__ import annotations

# How the content of a kind is shown, such as a conversation.
DISPLAY_KEY = "x-ui-display"
# The order in which the fields of a kind are shown.
FIELD_ORDER_KEY = "x-ui-field-order"
# The field that names an item.
TITLE_FIELD_KEY = "x-ui-title-field"
# The field of a message that names who says it.
ROLE_FIELD_KEY = "x-ui-role-field"
# The field of a conversation that lists who takes part in it.
PARTICIPANTS_FIELD_KEY = "x-ui-participants-field"
# The widget that a field is edited with.
WIDGET_KEY = "x-ui-widget"
# The fixed values of a field, each with its title and what it means.
VALUES_KEY = "x-ui-values"
# The value list of the workflow definition that a field takes its values from.
VALUE_LIST_KEY = "x-value-list"
# The field of the plan whose values a field takes, such as `elicitation_plan.topics`.
VALUE_FROM_KEY = "x-value-from"
# A field whose words a search of the items does not read, such as the whole text of a source.
SEARCH_EXCLUDED_KEY = "x-search-excluded"
