"""Public functions of the domain that take or return `dict[str, Any]`."""

LOOSE_DICT_SIGNATURES: set[str] = {
    "domain.registry.schema_dict",
    "domain.registry.schema_dict_at",
    "domain.rules.schema_with_value_lists",
}
