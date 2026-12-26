"""Making the file of an export and keeping it in the store."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.exports.domain.export import StoredFile

if TYPE_CHECKING:
    from khoailanggraph.modules.exports.application.ports import ExportFileStorage, ExportRenderers
    from khoailanggraph.modules.exports.domain.export import ExportFormat
    from khoailanggraph.modules.exports.domain.export_content import ExportContent
    from khoailanggraph.modules.exports.domain.export_template import ExportTemplateKey

# What separates the name of a file from its extension.
EXTENSION_SEPARATOR = "."


class ExportFileWriter:
    """Renders the file of a template in a format and stores it."""

    def __init__(self, renderers: ExportRenderers, files: ExportFileStorage) -> None:
        self._renderers = renderers
        self._files = files

    async def write(
        self, template: ExportTemplateKey, export_format: ExportFormat, content: ExportContent
    ) -> StoredFile:
        """The stored file, named after the template with the extension of the format."""
        payload = self._renderers.render(export_format, content)
        storage_key = await self._files.save(payload)
        extension = self._renderers.file_extension(export_format)
        return StoredFile(
            file_name=f"{template}{EXTENSION_SEPARATOR}{extension}",
            size_bytes=len(payload),
            storage_key=storage_key,
        )
