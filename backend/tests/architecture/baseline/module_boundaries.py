"""Imports into the files of another module, as `importer -> imported`."""

INTERNAL_IMPORTS: set[str] = {
    "modules.execution.infrastructure.replying -> features.assistant.recorder",
    "modules.execution.infrastructure.replying -> features.assistant.service",
    "modules.execution.infrastructure.message_router -> features.assistant.recorder",
    "modules.execution.infrastructure.message_schemas -> features.assistant.schemas",
    "modules.execution.infrastructure.thread_messages -> features.assistant.schemas",
    "modules.runs.infrastructure.usage -> features.assistant.models",
}
