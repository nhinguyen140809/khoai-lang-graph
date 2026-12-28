# KhoaiLangGraph backend

FastAPI + LangGraph backend of `khoai-lang-graph`: the multi-agent requirements
engineering workflow (elicitation -> analysis -> specification -> backlog ->
validation, with human review checkpoints) behind the `/api/v1` contract of
[docs/API.md](../docs/API.md).

This port is guided by the repository docs, in this priority order: the
frontend's current client calls (`frontend/src/mocks/**`, `frontend/src/features/*/*.types.ts`)
> [docs/API.md](../docs/API.md) > [docs/DATA_SHAPE.md](../docs/DATA_SHAPE.md) >
`docs/workflow/requirements_engineering.v1.json` > `docs/schemas/**` >
`docs/architecture/**`. Conventions: [CONTRIBUTING.md](../CONTRIBUTING.md).

## Layout

```
backend/
├── config/                     # app.yaml (limits, timeouts, retries, budgets), models.yaml, model prices
├── migrations/                 # Alembic
├── scripts/                    # developer scripts (OpenAPI export, seed, measures, sync from docs)
├── src/khoailanggraph/
│   ├── main.py                 # create_app(); no side effects until lifespan
│   ├── worker.py               # entry point of the worker process
│   ├── api/                    # HTTP edge: the router of /api/v1, error format, versions, OpenAPI
│   ├── composition/            # composition roots: container, settings, table registry, adapters
│   ├── modules/                # one package per business module, each with its layers
│   │   └── <module>/
│   │       ├── __init__.py     # public API: facade, frozen types, ports; no framework
│   │       ├── adapters.py     # what the infrastructure and the entry points import
│   │       ├── domain/         # entities, rules, errors; imports no framework
│   │       ├── application/    # use cases and the ports they need from outside
│   │       └── infrastructure/ # tables, stores, routes, schemas, clients of libraries
│   └── shared/                 # code that knows no business, in folders by topic
│       ├── kernel/             # the few types of the business that several modules show
│       ├── types/ entities/    # types and base behavior that every layer may import
│       ├── time/ ids/ texts/ files/ quantities/   # clock, ids, text, files, units
│       ├── http/               # session, idempotent requests, state and responses of a request
│       ├── settings/ database/ observability/ security/ jobs/       # platform
│       └── agents/ search/     # the agent loop and the document search
└── tests/                      # pytest; the folders follow the code
    ├── modules/<module>/       # the tests of one module
    ├── shared/ api/ composition/ database/ schemas/   # the other parts of the code
    ├── e2e/                    # a whole run through the API
    ├── architecture/           # what the linters cannot check (ratchets)
    └── support/ model_requests/   # helpers, and the snapshots of what is sent to a model
```

The modules are `accounts`, `artifacts`, `assistant`, `documents`, `execution`, `exports`,
`model_access`, `model_catalog`, `projects`, `runs`, `threads`, `trace_links`, `usage` and
`workflow`. A folder inside a layer groups the files of one responsibility (for example
`runs/infrastructure/stores/`). The evaluation harness is outside `backend/`, in
[`research/evals/`](../research/evals/README.md).

## Running

```bash
cd backend
uv sync                      # creates .venv and installs the package + dev deps
cp .env.example .env         # optional; every default runs without keys
uv run uvicorn khoailanggraph.main:app --reload --port 8000
```

- Health: http://localhost:8000/health - readiness: http://localhost:8000/ready
- API docs (OpenAPI): http://localhost:8000/docs
- The dev database is SQLite at `backend/data/khoailanggraph.db` (created on
  first use, git-ignored). The Compose stack and production set
  `DATABASE_URL` to PostgreSQL, such as `postgresql://user:password@host:5432/khoai`.
- SQLite gets its missing tables at start (outside production). PostgreSQL gets its schema from the
  migrations alone: run `uv run alembic upgrade head` before the API starts. Both use the same
  migrations.

## Configuration

| Where | What it holds |
|---|---|
| `.env` (copied from [`.env.example`](.env.example), never committed) | Keys, addresses and what differs between deployments |
| [`config/app.yaml`](config/app.yaml) | How the application behaves: limits, timeouts, retries, budgets |
| [`config/models.yaml`](config/models.yaml) | The models, the model of each role and the ones a user may pick |

A duration or a size in `config/app.yaml` is written with its unit: `500ms`, `30s`, `30d`, `10MB`.

`config/app.yaml` is the only place of the values it holds. To change one for everybody, edit the file;
to change it on one machine, set the variable named beside it, in `.env` or in the process
environment. The process environment wins over `.env`, and `.env` over the file. The application does
not start when the file misses a key or has one that no setting reads.

To add such a value, add a field marked `InFile("<section>.<key>")` to the class of its concern (the
platform's in `shared/settings/`, a module's in that module), and the key with its variable to the
file. Whether a value belongs there at all, and how
it is named, is in [CONTRIBUTING.md](CONTRIBUTING.md#where-a-value-lives).

## Demo with the frontend

```bash
# terminal 1 - the backend on :8001 with the demo database
uv run python scripts/seed_demo.py --reset
DATABASE_URL="sqlite:///$(pwd)/data/dev.db" uv run uvicorn khoailanggraph.main:app --port 8001

# terminal 2 - the frontend (Next.js proxies /api to the backend)
cd ../frontend
API_PROXY_TARGET=http://localhost:8001 pnpm dev     # NOT dev:mock
```

Sign in as `linh.pham@example.com` / `secret`; the seed creates the
fixture projects plus one finished run for "Mentor platform". The CSRF
rule accepts the application origins of `settings.csrf_allowed_origins`
(the Next server on `:3000` by default).

Every role answers through a real model: `config/models.yaml` names the default, called through the
OpenAI-compatible endpoint of the environment, so `backend/.env` needs `OPENAI_BASE_URL` and
`OPENAI_API_KEY`. A full real run takes 15-45 minutes and reports each step as it ends. The research
corpus is real too: DuckDuckGo's HTML endpoint with a Wikipedia fallback,
keyless - Tavily when `TAVILY_API_KEY` is set.

A model of the `allowlist` in `config/models.yaml` may set `base_url` and
`api_key_env` (the name of a variable in `backend/.env`, never the key). It is then
called through the OpenAI-compatible protocol at that address with that key, so one
run can use the gateway for some roles and another provider for others, for example
`gemini:gemini-2.5-flash` at `https://generativelanguage.googleapis.com/v1beta/openai/`
with `api_key_env: GEMINI_API_KEY`. A model without them uses `OPENAI_BASE_URL` and
`OPENAI_API_KEY`.

To change the model of a machine, set `DEFAULT_MODEL` in `backend/.env` to an `id` of the
allowlist, for example `DEFAULT_MODEL=anthropic:claude-haiku-5-5` with `ANTHROPIC_API_KEY`; it
replaces `defaults.model` of `config/models.yaml` for every role that the file maps to no other
model. A model whose provider refuses a temperature, as the Claude models do, sets
`accepts_temperature: false` in its entry, and its calls send none. The test suite
(`tests/conftest.py`) and the seed (`scripts/seed_demo.py`) install their
own scripted model and fixture corpus at the same seams, so they never call
a gateway whatever `.env` contains.

To browse the web app, or run its end-to-end tests, with that scripted model (a run
finishes in seconds and costs nothing), serve the API with `scripts/serve_demo.py` in
place of `uvicorn`:

```bash
DATABASE_URL="sqlite:///$(pwd)/data/dev.db" uv run python scripts/serve_demo.py --port 8001
```

Reviews follow `runs.defaults.review_checkpoints` of `config/app.yaml`, or the `run_config` of the
message that starts the run.

To keep a run in the repository as text, or to compare two runs with `git diff`:

```bash
uv run python scripts/export_run.py data/demo.db ../docs/demo/run
```

## Decision layer (Jev)

At three gates of the workflow, a bounded decision model
(`modules/workflow/requirements_graph/decisions/gate_decisions.py`) can check the value that the LLM gave: whether an
interview stops (`interview_turn_policy`), whether a spec has the right type and priority
(`spec_type_priority_review`), and whether the validation passed (`validation_status_review`).

It is set in the `decisions` section of `config/app.yaml`, where `provider` is one of:

| Provider | Who answers | Needs |
|---|---|---|
| `off` | Nobody; the value of the LLM stands | - |
| `mock` | A mock that agrees with the LLM, for smoke tests | - |
| `llm` | A model of the gateway, which picks one of the declared values | `OPENAI_API_KEY`, `OPENAI_BASE_URL` |
| `jev` | The service of typesafe.ai | `uv sync --group jev`, `TYPESAFE_API_KEY` |

To try one on your machine only, set `DECISION_PROVIDER` in `.env`.

- The `llm` provider asks `llm_model`, or the default model of `config/models.yaml`. Its answers have
  no confidence, so they are applied as they are (`applied_unrated`). A small model such as
  `openai:glm-5.2-No-Think` is much faster here.
- When the provider fails, or its SDK is not installed, `fallback_provider` answers and the log has
  `fallback_used=True`; the run goes on.
- `min_confidence` says what an answer with a confidence does. From `apply_answer` up, it
  replaces the value of the LLM. Between the two thresholds, the value of the LLM stays. Under
  `skip_review`, it stays and the decision is marked for a review by a person.

Each decision logs one structured `decision` line: the provider, the action per spec, the fallback and
the latency.

## Checks

```bash
uv run ruff format . && uv run ruff check .   # lint (line length 100)
uv run mypy src tests                          # strict type checking
uv run lint-imports                           # layering (import-linter)
uv run deptry src migrations                  # declared dependencies match the imports
uv run vulture                                # dead code (vulture_whitelist.py keeps false hits)
scripts/audit_dependencies.sh                 # known vulnerabilities of the locked dependencies
uv run pytest -n auto                         # unit + API tests, on SQLite, one worker per core
# the same tests on PostgreSQL, each on a database of its own that is dropped after it
TEST_POSTGRES_URL=postgresql://khoai:khoai@localhost:5432/postgres uv run pytest -n auto
```

The lint rules that were added after code existed mark each old violation on its line with
`# noqa: <rule> - older than the rule`, so new lines of the same file are still checked; Ruff
`RUF100` reports a mark that no longer applies. `tests/architecture/` checks what the linters
cannot (imports into another module, module length, loose dictionaries in the domain, bare `str`
for a closed set, unchecked types) the same way: each rule keeps its old violations in a baseline
in `tests/architecture/baseline/`. New code adds no mark and no baseline entry; both only shrink.

## Traces

The backend can send a trace of each run and of each answer of the assistant to a viewer: the steps,
every call to a model with its messages, tokens and cost, every call of a tool, and the lines that
were logged meanwhile. The viewer is MLflow, on http://localhost:5001 (set `MLFLOW_PORT` for another
port), which keeps its data in the `mlflow-data` volume.

The Docker Compose stack starts the viewer before the backend and sends the traces to it. To turn
them off, start the stack with `OTEL_EXPORTER_OTLP_ENDPOINT=` (empty).

For a backend on the host, the traces are off until an endpoint is set in `backend/.env`:

```bash
OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:5001
OTEL_EXPORTER_OTLP_HEADERS=x-mlflow-experiment-id=0
```

Start only the viewer, and wait until it answers, before the backend:

```bash
docker compose -f infra/docker-compose.yml up -d --wait mlflow
```

A run that waits for a review goes on in another trace, so a run may have several. This filter of
MLflow finds them all (`=` finds nothing on an attribute of a span). The first trace after MLflow
starts takes some seconds to appear:

```text
span.attributes.khoai.run_id LIKE '%<run id>%'
```

A trace holds the content of the project. Send it only to a viewer on your machine, or set
`TRACE_PAYLOADS` to `truncated` or `off`. The tracing of LangSmith, which comes with LangChain, is
switched off in the code.

## Runs, reviews and limits

A message starts a run that walks the workflow; the request answers at once with the run in `queued`
and the stream (`GET /runs/{id}/stream`) follows it. The
state after every step is stored, so a run that reaches a review the user asked for
(`review_checkpoints`) stops there with status `interrupted` and costs nothing while it waits;
`POST /runs/{id}/resume` continues it, and `retry` and a delivered message start a walk the same
way.

`RUN_EXECUTION` in the environment says where a run is walked and a message is answered:

| Value | Where |
|---|---|
| `background` (default) | On a thread of the API process. After a restart, the runs that were in a step fail (`server_restarted`) and the queued ones start |
| `worker` | In a worker, a process of its own; the API only stores jobs. The Docker Compose stack runs this way |
| `inline` | Inside the request (tests, scripts) |

To start the API and a worker by hand:

```bash
RUN_EXECUTION=worker uv run uvicorn khoailanggraph.main:app --port 8000
RUN_EXECUTION=worker uv run python -m khoailanggraph.worker     # as many as needed
```

Set the variable in `backend/.env` so that both read it. When a worker stops, planned or not, another
one goes on with the run: the step that was in progress is undone and done again, so its calls to the
model are paid twice. The cost of the run has both: the usage of a call is stored as soon as the call
returns, and only a call that was cut off is not known. A run whose worker stops
`worker.job.max_failures` times fails with `server_restarted`. Change the variable only while no run is
queued or working: the one mode does not pick up the runs of the other.

What happens at each limit; the values are in [`config/app.yaml`](config/app.yaml):

| Key | What happens |
|---|---|
| `runs.defaults.review_checkpoints` | A run pauses at these reviews when the request, the project and the user name none |
| `usage.default_monthly_budget_usd` | Over the budget, `429 budget_exceeded`; a user may have a budget of their own |
| `runs.step_timeout` | A step that has worked for longer gets no further call to a model (`timeout`) |
| `runs.tool_timeout` | The run fails with `timeout` |
| `llm.call_timeout` | The client gives up the call to the model |
| `rate_limits.max_requests` | `429 rate_limited` with `Retry-After`. Opening the activity of a finished run reads about 60 items |
| `rate_limits.max_run_requests` | The same, for a message, an answer to a review and a retry, which make a model work |
| `rate_limits.max_auth_attempts` | The same, on login and registration from one IP address |
| `rate_limits.max_login_attempts` | The same, on login to one account, from all addresses together |
| `worker.max_concurrent` | More runs, or more messages for the assistant, wait in the queue |

A rate limit may be used up at once; after that, one more request passes each time a part of
`rate_limits.period` has gone (with 20 in `1m`, every 3 seconds). `RATE_LIMIT_STORE` says where the
requests are counted: `memory` (default) in the process, for one process that serves the API, or
`database`, for several processes together, as in the Docker Compose stack.

Behind a reverse proxy, every request comes from the address of the proxy. Set the variable
`FORWARDED_ALLOW_IPS` of Uvicorn to the address of the proxy, so that the limit of an address counts
the client that `X-Forwarded-For` names. Name only proxies there: a client that is trusted can write
any address. Uvicorn reads the variable from its own environment, not from `backend/.env`. The
development server of the web app does not send the header, so behind it all people count as one
address.
