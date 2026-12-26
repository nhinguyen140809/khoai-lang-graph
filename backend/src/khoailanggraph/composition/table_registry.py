"""The tables of every module: importing this module registers them on `Base.metadata`.

The composition root may import the inside of every module, so the tables come together here and
no module needs to know the tables of another. The entry points, the migrations and the tests
import it."""

from khoailanggraph.modules.accounts.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.artifacts.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.assistant.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.documents.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.exports.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.projects.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.runs.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.threads.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.trace_links.infrastructure.tables import *  # noqa: F403
from khoailanggraph.modules.usage.infrastructure.tables import *  # noqa: F403
from khoailanggraph.shared.http.idempotent_requests.idempotency_keys import *  # noqa: F403
from khoailanggraph.shared.jobs.models import *  # noqa: F403
from khoailanggraph.shared.security.rate_limits import *  # noqa: F403
