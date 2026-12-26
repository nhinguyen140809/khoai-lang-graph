"""Which template and format an export request may name: a template of the workflow, one of the
formats it lists, and a format that a renderer can make."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.exports.domain import messages
from khoailanggraph.modules.exports.domain.export import ExportFormat
from khoailanggraph.modules.exports.domain.export_template import ExportTemplate, ExportTemplateKey
from khoailanggraph.shared.types.errors import field_invalid

if TYPE_CHECKING:
    from khoailanggraph.modules.exports.application.ports import ExportTemplates

# The fields of the request that a problem names.
TEMPLATE_FIELD = "template"
FORMAT_FIELD = "format"


@dataclass(frozen=True, slots=True)
class CheckedExportRequest:
    """The template and the format of a request that passed the rules."""

    template: ExportTemplate
    export_format: ExportFormat


class ExportRequestRules:
    """The rules of the template and the format that a request names."""

    def __init__(
        self, templates: ExportTemplates, renderable_formats: frozenset[ExportFormat]
    ) -> None:
        self._templates = templates
        self._renderable_formats = renderable_formats

    def checked(self, template_key: str, format_name: str) -> CheckedExportRequest:
        """The template and the format; `validation_failed` at the field that breaks a rule,
        the template first."""
        template = self._templates().get(ExportTemplateKey(template_key))
        if template is None:
            raise field_invalid(field=TEMPLATE_FIELD, message=messages.NOT_A_TEMPLATE)
        if format_name not in template.formats:
            listed = ", ".join(template.formats)
            message = messages.TEMPLATE_FORMATS.format(formats=listed)
            raise field_invalid(field=FORMAT_FIELD, message=message)
        if format_name not in self._renderable_formats:
            raise field_invalid(field=FORMAT_FIELD, message=messages.FORMAT_NOT_AVAILABLE)
        return CheckedExportRequest(template, ExportFormat(format_name))
