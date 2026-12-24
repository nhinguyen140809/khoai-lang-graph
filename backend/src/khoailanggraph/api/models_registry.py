"""The model registry: importing this module registers every ORM table.

The api layer is the composition root of the HTTP wiring, so this is where
the feature models come together — imports below it (platform, domain) stay
ignorant of features, exactly as the import rules demand. Tests and
migrations import this module to have the tables on Base.metadata.
"""

from khoailanggraph.features.assistant.models import *  # noqa: F403
from khoailanggraph.features.exports.models import *  # noqa: F403
from khoailanggraph.features.runs.models import *  # noqa: F403
from khoailanggraph.modules.accounts.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.artifacts.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.documents.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.projects.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.threads.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.trace_links.infrastructure.tables import *  # noqa: F403
from khoailanggraph.platform.idempotency import *  # noqa: F403
from khoailanggraph.platform.jobs.models import *  # noqa: F403
from khoailanggraph.platform.rate_limits import *  # noqa: F403
