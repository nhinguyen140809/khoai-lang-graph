"""The face of a persona, as a model is asked for it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import Field, JsonValue, field_validator

from khoailanggraph.modules.artifacts.domain.content.faces import FaceSpec, color_roles, parts

if TYPE_CHECKING:
    from collections.abc import Iterable


def _name_keys(schema: dict[str, JsonValue], keys: Iterable[str]) -> None:
    """List the keys of a map. Some providers refuse an object whose keys are free."""
    schema["properties"] = {key: {"type": ["string", "null"]} for key in keys}
    schema["additionalProperties"] = False


class FaceOutput(FaceSpec):
    """A face spec whose schema names every part and every color role of the catalog."""

    parts: dict[str, str | None] = Field(
        default_factory=dict,
        description=FaceSpec.model_fields["parts"].description,
        json_schema_extra=lambda schema: _name_keys(schema, [part["key"] for part in parts()]),
    )
    colors: dict[str, str] = Field(
        default_factory=dict,
        description=FaceSpec.model_fields["colors"].description,
        json_schema_extra=lambda schema: _name_keys(schema, color_roles()),
    )

    @field_validator("colors", mode="before")
    @classmethod
    def _without_nulls(cls, value: object) -> object:
        """A role that the model leaves null keeps the color of the palette."""
        if not isinstance(value, dict):
            return value
        return {role: token for role, token in value.items() if token is not None}
