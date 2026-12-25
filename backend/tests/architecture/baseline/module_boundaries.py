"""Imports into the files of another module, as `importer -> imported`."""

INTERNAL_IMPORTS: set[str] = {
    "api.router -> features.exports.router",
    "api.router -> features.runs.router",
    "features.assistant.commands -> features.runs.models",
    "features.assistant.recorder -> features.runs.models",
    "features.assistant.recorder -> features.runs.service",
    "features.assistant.service -> features.runs.models",
    "features.assistant.service -> features.runs.service",
    "features.assistant.tools.runs -> features.runs.models",
    "features.assistant.tools.runs -> features.runs.usage",
    "features.runs.replying -> features.assistant.recorder",
    "features.runs.replying -> features.assistant.service",
    "features.runs.message_router -> features.assistant.recorder",
    "features.runs.schemas -> features.assistant.schemas",
    "features.runs.service -> features.assistant.schemas",
    "features.runs.usage -> features.assistant.models",
    "main -> features.runs.jobs",
}
