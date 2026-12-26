"""The shared kernel: the few types of the business that several modules show and none may import
from the module that owns them, such as the ids of the aggregates, the status of a run and the kinds
of the workflow. The rest of the shared code knows no business and never imports this package."""
