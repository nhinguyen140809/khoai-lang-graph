# KhoaiLangGraph backend

FastAPI + LangGraph backend of `khoai-lang-graph`: the multi-agent requirements
engineering workflow (elicitation → analysis → specification → backlog →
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
├── config/models.yaml          # model profiles + role mapping + allowlist
├── scripts/                    # developer scripts (schema export, codegen)
├── src/khoailanggraph/
│   ├── main.py                 # create_app(); no side effects until lifespan
│   ├── api/                    # HTTP wiring: routers under /api/v1, shared schemas
│   ├── features/               # one package per business feature (vertical slice)
│   ├── agents/                 # LangGraph graphs; never import features/ or api/
│   ├── llm/                    # provider-agnostic model layer (role -> model)
│   ├── tools/ integrations/    # agent tools and external clients
│   ├── platform/               # db engine, storage, run executor
│   ├── domain/                # content models + integrity rules; imports nothing
│   └── settings/               # pydantic-settings + structlog
├── migrations/                 # Alembic (created with the first schema)
└── tests/                      # pytest: unit + API parity (httpx/ASGI)
```

## Running

```bash
cd backend
uv sync                      # creates .venv and installs the package + dev deps
cp .env.example .env         # optional; every default runs without keys
uv run uvicorn khoailanggraph.main:app --reload --port 8000
```

- Health: http://localhost:8000/health — readiness: http://localhost:8000/ready
- API docs (OpenAPI): http://localhost:8000/docs
- The dev database is SQLite at `backend/data/khoailanggraph.db` (created on
  first use, git-ignored). Production sets `DATABASE_URL` to PostgreSQL;
  migrations are shared (`alembic upgrade head`).

## Demo with the frontend

```bash
# terminal 1 — the backend on :8001 with the demo database
uv run python scripts/seed_demo.py --reset
DATABASE_URL="sqlite:///$(pwd)/data/dev.db" uv run uvicorn khoailanggraph.main:app --port 8001

# terminal 2 — the frontend (Next.js proxies /api to the backend)
cd ../frontend
API_PROXY_TARGET=http://localhost:8001 pnpm dev     # NOT dev:mock
```

Sign in as `linh.pham@example.com` / `secret`; the seed creates the
fixture projects plus one finished run for «Mentor platform». The CSRF
rule accepts the application origins of `settings.csrf_allowed_origins`
(the Next server on `:3000` by default).

Every role answers through a real model — `config/models.yaml` defaults to
`openai:glm-5.2` through the BioTuring gateway (the vn endpoint for low
latency), so `backend/.env` needs `OPENAI_BASE_URL` + `OPENAI_API_KEY`, and
a full real run takes 15–45 minutes and reports each step as it ends. The research
corpus is real too: DuckDuckGo's HTML endpoint with a Wikipedia fallback,
keyless — Tavily when `TAVILY_API_KEY` is set.

A model of the `allowlist` in `config/models.yaml` may set `base_url` and
`api_key_env` (the name of a variable in `backend/.env`, never the key). It is then
called through the OpenAI-compatible protocol at that address with that key, so one
run can use the gateway for some roles and another provider for others, for example
`gemini:gemini-2.5-flash` at `https://generativelanguage.googleapis.com/v1beta/openai/`
with `api_key_env: GEMINI_API_KEY`. A model without them uses `OPENAI_BASE_URL` and
`OPENAI_API_KEY`. The test suite
(`tests/conftest.py`) and the seed (`scripts/seed_demo.py`) install their
own scripted model and fixture corpus at the same seams, so they never call
a gateway whatever `.env` contains.

To browse the web app, or run its end-to-end tests, with that scripted model (a run
finishes in seconds and costs nothing), serve the API with `scripts/serve_demo.py` in
place of `uvicorn`:

```bash
DATABASE_URL="sqlite:///$(pwd)/data/dev.db" uv run python scripts/serve_demo.py --port 8001
```

Reviews follow `DEFAULT_REVIEW_CHECKPOINTS` (every checkpoint when it is unset), or the
`run_config` of the message that starts the run.

To keep a run in the repository as text, or to compare two runs with `git diff`:

```bash
uv run python scripts/export_run.py data/demo.db ../docs/demo/run
```

## Decision layer (Jev)

The three workflow gate points — should an interview stop
(`interview_turn_policy`), does a spec have the right type/priority
(`spec_type_priority_review`), did validation pass
(`validation_status_review`) — consult a bounded, calibrated decision model
(`agents/requirements_engineering/decisions.py`) before applying the LLM's
own value. It is **off by default**; opt in through `backend/.env` (or the
real environment — env vars outrank the file):

```bash
DECISION_PROVIDER=mock   # luôn đồng ý default của LLM — smoke-test, không cần gì thêm
DECISION_PROVIDER=llm    # dùng CHÍNH gateway BioTuring (key OPENAI_* sẵn có)
DECISION_PROVIDER=jev    # qua typesafe.ai — cần group dưới + TYPESAFE_API_KEY
```

`llm` hỏi gateway bằng câu hỏi bounded (chỉ chọn giá trị khai báo sẵn,
không tự do diễn giải), mỗi câu trả lời không kèm confidence nên được áp
dụng nguyên trạng (`applied_unrated`). Nhanh hơn hẳn khi ghép
`DECISION_MODEL=openai:glm-5.2-No-Think` (mặc định dùng model default của
`config/models.yaml`).

`jev` cần SDK: `uv sync --group jev`, và client đọc `TYPESAFE_API_KEY` /
`TYPESAFE_BASE_URL` từ môi trường. Thiếu SDK hoặc lỗi call → tự fallback
theo `DECISION_FALLBACK` (default `mock`) với `fallback_used=True` trong
log — không bao giờ crash run.

High-confidence answers replace the LLM's (`auto`), mid-confidence keep
them, very low confidence flag the decision for human review. Every
decision logs one structured `decision` line (provider, per-spec action,
fallback, latency). The thresholds are tunable: `DECISION_AUTO_CONFIDENCE`,
`DECISION_REVIEW_CONFIDENCE`.

## Checks

```bash
uv run ruff format . && uv run ruff check .   # lint (line length 100)
uv run mypy src tests                          # strict type checking
uv run lint-imports                           # layering (import-linter)
uv run deptry src migrations                  # declared dependencies match the imports
uv run vulture                                # dead code (vulture_whitelist.py keeps false hits)
uv run pytest                                 # unit + API tests
```

The lint rules that were added after code existed mark each old violation on its line with
`# noqa: <rule> - older than the rule`, so new lines of the same file are still checked; Ruff
`RUF100` reports a mark that no longer applies. `tests/architecture/` checks what the linters
cannot (imports into another module, module length, loose dictionaries in the domain, bare `str`
for a closed set, unchecked types) the same way: each rule keeps its old violations in a baseline
in `tests/architecture/baseline/`. New code adds no mark and no baseline entry; both only shrink.

## Traces

A trace viewer (MLflow) runs on demand in the development stack:

```bash
docker compose -f infra/docker-compose.yml --profile tracing up mlflow
```

It is on http://localhost:5001 (set `MLFLOW_PORT` for another port) and keeps its data in the
`mlflow-data` volume. It receives OpenTelemetry spans on `/v1/traces`; the backend does not send
any yet.

## Runs, reviews and limits

A message starts a run that walks the workflow on a thread of the API process; the request
answers at once with the run in `queued` and the stream (`GET /runs/{id}/stream`) follows it. The
state after every step is stored, so a run that reaches a review the user asked for
(`review_checkpoints`) stops there with status `interrupted` and costs nothing while it waits;
`POST /runs/{id}/resume` continues it, and `retry` and a delivered message start a walk the same
way. After a restart the API fails the runs that were in a step (`server_restarted`) and starts the
queued ones.

Settings (environment variables, all optional):

| Variable | Default | Meaning |
|---|---|---|
| `RUN_EXECUTION` | `background` | `inline` walks the run inside the request (tests, scripts) |
| `DEFAULT_REVIEW_CHECKPOINTS` | every checkpoint | JSON list of the reviews a run pauses at when no level names any; `[]` pauses at none |
| `DEFAULT_MONTHLY_BUDGET_USD` | `20.0` | Budget of a user without one of their own; `429 budget_exceeded` when spent |
| `NODE_TIMEOUT_SECONDS` | `900` | A step older than this gets no further call to a model (`timeout`) |
| `TOOL_TIMEOUT_SECONDS` | `60` | One call of a tool (search, documents); over it the run fails with `timeout` |
| `LLM_CALL_TIMEOUT_SECONDS` | `300` | One call to a model, set on the client |
| `REQUESTS_PER_MINUTE` | `1200` | Per user; `429 rate_limited` with `Retry-After`. Opening the activity of a finished run reads about 60 items |
| `AUTH_ATTEMPTS_PER_MINUTE` | `20` | Per IP address, on login and register |
