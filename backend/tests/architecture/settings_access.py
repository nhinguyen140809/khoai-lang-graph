"""The settings and the state of the application are read where the application is put together.

The rest of the code receives what it needs: a class through its constructor, a function as an
argument, a route through its dependencies, a node through the context of its run. The state of a
request has one owner too, and the config of a graph is read only by what walks the graph. A script
is a process of its own: it reads the settings once, in its `main`, and hands them down.
"""

from __future__ import annotations

import ast

from architecture.baseline.settings_access import AMBIENT_READS
from architecture.ratchet import Rule
from architecture.sources import BACKEND, source_files

# The only modules that know how the state of the application is kept.
STATE_OWNERS = ("main", "shared.http.state.app_state")
# The only module that knows how the state of a request is kept.
REQUEST_STATE_OWNER = "shared.http.state.request_state"
# The only module that hands a graph what its nodes need.
GRAPH_WALKER = "modules.execution.infrastructure.walk.graph_walker"
GRAPH_CONFIG = "configurable"
SETTINGS_PACKAGE = "shared.settings"
SCRIPTS = BACKEND / "scripts"
SCRIPT_ENTRY = "main"
# The entry points, the HTTP layer and the dependencies of the routes put the application together.
ASSEMBLY = (
    "main",
    "worker",
    "api.",
    "shared.http.state.app_state",
    "shared.http.",
    "shared.settings",
)
ASSEMBLY_MODULE = ".dependencies"
SETTINGS_READERS = frozenset(
    {"get_settings", "platform_settings_of", "platform_settings", "CurrentPlatformSettings"}
)
# The bases of the classes of settings: each reads the environment when built. The settings of
# the platform are one of them, though their own base is a plain model.
SETTINGS_BASES = frozenset({"BaseSettings", "EnvSettings", "PlatformSettings"})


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


def _is_settings_class(node: ast.AST) -> bool:
    """A class of settings, kept by the settings package or by a module: it reads the environment
    when built."""
    if not isinstance(node, ast.ClassDef):
        return False
    bases = {base.id for base in node.bases if isinstance(base, ast.Name)}
    return node.name in SETTINGS_BASES or bool(bases & SETTINGS_BASES)


def _settings_classes() -> frozenset[str]:
    """The classes of settings, wherever they are kept."""
    return frozenset(
        node.name
        for source in source_files()
        for node in ast.walk(source.tree)
        if isinstance(node, ast.ClassDef) and _is_settings_class(node)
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


def _assembles(module: str) -> bool:
    return module.endswith(ASSEMBLY_MODULE) or module.startswith(ASSEMBLY)


def _script_reads(tree: ast.Module) -> int:
    """How many times a script calls a reader of the settings outside its entry function."""
    reads = 0
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == SCRIPT_ENTRY:
            continue
        reads += sum(
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id in SETTINGS_READERS
            for call in ast.walk(node)
        )
    return reads


def script_reads() -> dict[str, int]:
    """For each script, how many times it fetches settings outside its `main`."""
    found = {}
    for path in sorted(SCRIPTS.glob("*.py")):
        reads = _script_reads(ast.parse(path.read_text(encoding="utf-8")))
        if reads:
            found[f"scripts.{path.stem}"] = reads
    return found


def ambient_reads() -> dict[str, int]:
    """For each module and script, how many times it fetches settings or state that it should be
    given."""
    found, classes = script_reads(), _settings_classes()
    for source in source_files():
        nodes = list(ast.walk(source.tree))
        reads = 0 if source.name in STATE_OWNERS else sum(map(_is_state_of_app, nodes))
        if source.name != REQUEST_STATE_OWNER:
            reads += sum(map(_is_state_of_request, nodes))
        if source.name != GRAPH_WALKER:
            reads += sum(map(_names_graph_config, nodes))
        if not _assembles(source.name):
            reads += sum(_imports_reader(node) or _names_reader(node) for node in nodes)
        if not any(map(_is_settings_class, nodes)):
            reads += sum(_builds(node, classes) for node in nodes)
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
