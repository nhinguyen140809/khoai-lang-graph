"""The adapters of the trace links, for the infrastructure of the other modules and the composition
roots: the link store over a session, the traceability over the item reads, the views and the
routes. The domain and the application of another module import the package instead, which holds no
framework."""

from khoailanggraph.modules.trace_links.infrastructure.dependencies import build_traceability
from khoailanggraph.modules.trace_links.infrastructure.link_store import (
    remove_links_of_steps,
    trace_link_store,
)
from khoailanggraph.modules.trace_links.infrastructure.router import router
from khoailanggraph.modules.trace_links.infrastructure.views import coverage_view, matrix_view

__all__ = [
    "build_traceability",
    "coverage_view",
    "matrix_view",
    "remove_links_of_steps",
    "router",
    "trace_link_store",
]
