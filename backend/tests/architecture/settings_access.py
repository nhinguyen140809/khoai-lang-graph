"""The settings and the state of the application are read where the application is put together.

The rest of the code receives what it needs: a class through its constructor, a function as an
argument, a route through its dependencies, a node through the context of its run. The state of a
request has one owner too, and the config of a graph is read only by what walks the graph. A call
to the registry of the models that the process keeps counts too, until a container hands it in.
"""

from __future__ import annotations

import ast

from architecture.baseline.settings_access import AMBIENT_READS
from architecture.ratchet import Rule
from architecture.sources import source_files

# The only modules that know how the state of the application is kept.
STATE_OWNERS = ("main", "platform.app_state")
# The only module that knows how the state of a request is kept.
REQUEST_STATE_OWNER = "platform.http.request_state"
# The only module that hands a graph what its nodes need.
GRAPH_WALKER = "features.runs.executor"
GRAPH_CONFIG = "configurable"
SETTINGS_PACKAGE = "settings"
# The entry points, the HTTP layer and the dependencies of the routes put the application together.
ASSEMBLY = ("main", "worker", "api.", "platform.app_state", "platform.http.", "settings")
ASSEMBLY_MODULE = ".dependencies"
SETTINGS_READERS = frozenset({"get_settings", "settings_of", "app_settings", "CurrentSettings"})
# The registry of the models and the settings of the models, kept for the whole process by the one
# module that owns them until a container holds them.
MODEL_ACCESS_OWNER = "llm.registry"
MODEL_ACCESS_READERS = frozenset({"default_registry", "llm_settings"})


def _is_state_of_app(node: ast.AST) -> bool:
    """`app.state` or `request.app.state`, read whole or for one attribute."""
    if not (isinstance(node, ast.Attribute) and node.attr == "state"):
        return False
    owner = node.value
    return (isinstance(owner, ast.Name) and owner.id == "app") or (
        isinstance(owner, ast.Attribute) and owner.attr == "app"
    )


def _is_state_of_request(node: ast.AST) -> bool:
    """`request.state`, read whole or for one attribute."""
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "state"
        and isinstance(node.value, ast.Name)
        and node.value.id == "request"
    )


def _settings_classes() -> frozenset[str]:
    """The classes of the settings package, each of which reads the environment when built."""
    return frozenset(
        node.name
        for source in source_files()
        if source.name.startswith(SETTINGS_PACKAGE)
        for node in ast.walk(source.tree)
        if isinstance(node, ast.ClassDef)
    )


def _builds(node: ast.AST, classes: frozenset[str]) -> bool:
    """A class of settings built in place."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
    return name in classes


def _names_graph_config(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value == GRAPH_CONFIG


def _imports_reader(node: ast.AST) -> bool:
    return isinstance(node, ast.ImportFrom) and any(
        alias.name in SETTINGS_READERS for alias in node.names
    )


def _names_reader(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr in SETTINGS_READERS


def _calls_model_access(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
    return name in MODEL_ACCESS_READERS


def _assembles(module: str) -> bool:
    return module.endswith(ASSEMBLY_MODULE) or module.startswith(ASSEMBLY)


def ambient_reads() -> dict[str, int]:
    """For each module, how many times it fetches settings or state that it should be given."""
    found, classes = {}, _settings_classes()
    for source in source_files():
        nodes = list(ast.walk(source.tree))
        reads = 0 if source.name in STATE_OWNERS else sum(map(_is_state_of_app, nodes))
        if source.name != REQUEST_STATE_OWNER:
            reads += sum(map(_is_state_of_request, nodes))
        if source.name != GRAPH_WALKER:
            reads += sum(map(_names_graph_config, nodes))
        if not _assembles(source.name):
            reads += sum(_imports_reader(node) or _names_reader(node) for node in nodes)
        if not source.name.startswith(SETTINGS_PACKAGE):
            reads += sum(_builds(node, classes) for node in nodes)
        if source.name != MODEL_ACCESS_OWNER:
            reads += sum(map(_calls_model_access, nodes))
        if reads:
            found[source.name] = reads
    return found


RULE = Rule(
    name="settings are handed in, not fetched",
    advice="take these as arguments, or through the dependencies module of the feature",
    baseline_name="AMBIENT_READS",
    find=ambient_reads,
    baseline=AMBIENT_READS,
)
