"""Public functions of the domain that take or return `dict[str, Any]`."""

LOOSE_DICT_SIGNATURES: set[str] = {
    "domain.faces.catalog.face_catalog",
    "domain.faces.catalog.palette_of",
    "domain.faces.catalog.part_of",
    "domain.faces.catalog.parts",
    "domain.faces.catalog.token_of",
    "domain.faces.catalog.variant_of",
    "domain.registry.schema_dict",
    "domain.registry.schema_dict_at",
    "domain.rules.schema_with_value_lists",
}
