<div align="center">

# KhoaiLangGraph

**A multi-agent system that turns a product idea into reviewed requirements and a backlog.**

[![Project Status: WIP](https://www.repostatus.org/badges/latest/wip.svg)](https://www.repostatus.org/#wip)
[![Backend CI](https://github.com/nhinguyen140809/khoai-lang-graph/actions/workflows/backend-ci.yml/badge.svg)](https://github.com/nhinguyen140809/khoai-lang-graph/actions/workflows/backend-ci.yml)
[![Frontend CI](https://github.com/nhinguyen140809/khoai-lang-graph/actions/workflows/frontend-ci.yml/badge.svg)](https://github.com/nhinguyen140809/khoai-lang-graph/actions/workflows/frontend-ci.yml)
[![Python](https://img.shields.io/badge/python-3.13-blue)](https://www.python.org/)
[![TypeScript](https://img.shields.io/badge/typescript-strict-3178c6)](https://www.typescriptlang.org/)
[![Conventional Commits](https://img.shields.io/badge/Conventional%20Commits-1.0.0-fe5196)](https://www.conventionalcommits.org)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Overview](#overview) |
[Status](#status-and-roadmap) |
[Architecture](#architecture) |
[Getting Started](#getting-started) |
[Model Configuration](#model-configuration) |
[Contributing](CONTRIBUTING.md) |
[Docs](docs/)

</div>

> [!IMPORTANT]
> **In development.** This is a capstone project that is not complete: parts are missing, and
> behavior and data formats may change without notice. What is not built yet is marked
> "planned", see [Status and roadmap](#status-and-roadmap).

## Overview

A user describes a product idea. A team of agents built on LangGraph plans the elicitation, researches sources, writes personas, interviews them, analyses the answers, and writes the requirements and the backlog. The user reviews the work between stages and decides how the run continues.

- **Workflow:** planning, research, personas, interviews, analysis, specification, backlog, validation.
- **Human review:** a run stops at the review points it was asked for, and waits there at no cost.
- **Live progress:** the steps of a run reach the web app over server-sent events.
- **Traceability:** items are linked to what they came from, down to the passage of a source.
- **Documents:** the user can upload documents, read the results, ask the agents for changes in the chat and export them as Markdown, CSV or JSON.
- **Two views:** a user view for a person without a technical background, with the agents, the chat and the documents beside it, and a developer view on the `dev.` host, with a document tree, the activity of a run and the trace graph.

## Demonstration

The screens below come from a run with real models, started from a one-line idea in Vietnamese and one note of a university advisor. The web app was driven by a script (`pnpm demo`, see [frontend/README.md](frontend/README.md#demonstration)); the output is in English, the default language of a project. The run behind them, with its steps, cost, failures, chat and documents, is written out in [docs/demo/run](docs/demo/run/summary.md).

### User view

For a person without a technical background: the agents and the chat, with the documents beside it.

| Start from an idea | The run stops to ask |
| :---: | :---: |
| ![Start screen with the idea typed in](docs/demo/01-start.png) | ![A question about which students to serve first](docs/demo/02-clarifying-question.png) |
| **The agents at work** | **What an agent reports** |
| ![The interviewer talking with a simulated student](docs/demo/03-agents-at-work.png) | ![The analyst reporting the requirements and the open conflict while the specification is written](docs/demo/04-agent-report.png) |
| **A requirement** | **An interviewee** |
| ![One requirement beside the chat](docs/demo/05-requirement.png) | ![The profile of an interviewee beside the chat](docs/demo/06-persona.png) |

### Developer view

On the `dev.` host: a document tree, the activity of a run and the trace graph.

![Trace graph around one requirement](docs/demo/07-trace.png)

Output quality is still being worked on: some simulated interviews stop after one question, and the final validation of this run still reported open problems.

## Status and Roadmap

Built:

- [x] Agent workflow from a product idea to requirements and a backlog, with review points
- [x] Web app connected to the API, with live progress, reviews, documents and traceability
- [x] Upload of documents and export as Markdown, CSV or JSON
- [x] Docker Compose development stack, on PostgreSQL
- [x] CI for the backend and the web app
- [x] Evaluation harness that measures each change of the agents (`research/evals/`)

Planned, not built yet:

- [ ] Object storage for files and a vector store for search
- [ ] Tracing of model calls (Langfuse or LangSmith)
- [ ] More model providers, and model overrides through environment variables
- [ ] Production deployment
- [ ] Task runner, git hooks, releases and automated dependency updates
- [ ] Comparison of methods for the research track (`research/`)

## Architecture

```mermaid
flowchart LR
    U[User] --> FE[Web app<br/>Next.js]
    FE -- REST / SSE --> API[API<br/>FastAPI]
    API --> G[Agent workflows<br/>LangGraph]
    G --> M[Model layer<br/>llm/]
    M --> LLM[(OpenAI-compatible<br/>or Anthropic)]
    G --> S[Web and paper search]
    API --> DB[(SQLite or PostgreSQL<br/>app data and run state)]
```

- **Web app:** talks to the API through typed clients that check each response against a schema.
- **Backend:** a modular monolith. Each business feature is a module in `modules/<name>/`, whose `domain/` holds the rules that need no infrastructure; the graphs in `modules/workflow/` never import other modules or HTTP code, and code that knows no feature lives in `shared/`. The layering is checked by import-linter.
- **Model layer:** the only place that creates chat models. Agents ask for a role, never for a model.

Diagrams and details: [`docs/architecture/`](docs/architecture/).

## Tech Stack

| Part | Choices |
|---|---|
| Backend | Python, FastAPI, LangGraph, Pydantic, SQLAlchemy, Alembic, structlog |
| Frontend | Next.js 16, React 19, TypeScript (strict), Tailwind CSS, shadcn/ui, TanStack Query, Zustand, Zod |
| Backend checks | Ruff, mypy (strict), import-linter, pytest |
| Frontend checks | ESLint, Prettier, `tsc`, Vitest, Testing Library, MSW, Playwright |
| Tooling | uv, pnpm, Docker Compose, GitHub Actions |

## Repository Structure

```text
khoai-lang-graph/
├── backend/            # FastAPI + LangGraph, see backend/README.md
│   ├── config/         # model profiles
│   ├── migrations/
│   ├── scripts/        # demo seed, demo server and run export
│   ├── src/khoailanggraph/
│   └── tests/
├── frontend/           # Next.js web app, see frontend/README.md
│   ├── src/            # app/ routes, modules/ by domain, shared/, mocks/
│   └── tests/          # e2e/, screenshots/, demo/, shared/
├── docs/               # API, data shapes, architecture, workflow definitions, UI
├── infra/              # docker-compose.yml of the development stack
├── notebooks/          # demonstration and benchmark runs
└── scripts/            # database diagram rendering
```

## Getting Started

### Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.13 | pinned in `backend/.python-version`, managed by [uv](https://docs.astral.sh/uv/) |
| Node.js | 26 | pinned in `.nvmrc` |
| pnpm | 11 | `npm install -g pnpm` |
| Docker with Compose | recent | only for the Compose setup |

On Windows, work inside WSL2 and keep the repository on the Linux filesystem.

### Short commands

With [`just`](https://just.systems) installed (`brew install just`), from the root of the repository:

| Command | Starts |
|---|---|
| `just up` | Everything in containers: the database, the API, the worker and the web app |
| `just backend` | The API alone on port 8000 |
| `just web` | The web app alone on port 3000, which sends `/api` to port 8000 |

`just eval` measures the workflow on written cases; its commands are in the [README of the evaluation](research/evals/README.md).

The API starts with no variable set, on a SQLite file. A run or an answer of the assistant needs the key of the model provider in `backend/.env`.

### Run without keys (scripted model)

The demo server answers with a scripted model and fixed sources, so a run finishes in seconds and costs nothing.

```bash
# terminal 1: API on :8000
cd backend
uv sync
export DATABASE_URL="sqlite:///$(pwd)/data/dev.db"
uv run python scripts/seed_demo.py --reset     # deletes this database, then loads the demo data
uv run python scripts/serve_demo.py --port 8000

# terminal 2: web app on :3000, proxying /api to :8000
cd frontend
pnpm install
pnpm dev
```

Open http://localhost:3000 and sign in as `linh.pham@example.com` / `secret`. The developer view is at http://dev.localhost:3000; the API accepts it only when `CSRF_ALLOWED_ORIGINS` lists that address too, for example `'["http://localhost:3000","http://dev.localhost:3000"]'`.

To work on the web app alone, `pnpm dev:mock` answers every request from mocks.

### Run with real models

```bash
cd backend
cp .env.example .env     # set OPENAI_API_KEY, and OPENAI_BASE_URL for another endpoint
uv run uvicorn khoailanggraph.main:app --reload --port 8000
```

Start the web app as above. A real run takes minutes and costs money. The API documentation is at http://localhost:8000/docs.

### Run with Docker Compose

```bash
cp backend/.env.example backend/.env     # then set the keys
docker compose -f infra/docker-compose.yml up --build
```

The runs and the answers of the assistant are done by the service `worker`; restart it after a change of the backend code (`docker compose -f infra/docker-compose.yml restart worker`). The data is in PostgreSQL, on port 5432 of this machine (`POSTGRES_PORT` for another), and each start applies the missing migrations. Load the demo data with `docker compose -f infra/docker-compose.yml --profile tools run --rm seed`, which empties the database first.

The models are those of `backend/config/models.yaml`. To use another file of `backend/config/`, for example a copy of `models.gateway.example.yaml` named `models.gateway.yaml`, set `MODELS_CONFIG_FILE=/app/config/models.gateway.yaml`.

### Environment variables

The keys and addresses of the backend are listed in [`backend/.env.example`](backend/.env.example), those of the web app in [`frontend/README.md`](frontend/README.md#environment-variables). Never commit `.env`.

The limits, timeouts, retries and budgets of the backend are in [`backend/config/app.yaml`](backend/config/app.yaml), grouped by topic; each value names the variable that overrides it.

## Model Configuration

Goal: switch the model or the provider without touching agent code.

**1. Models are `provider:model` strings.** The provider `openai` covers every endpoint that speaks the OpenAI protocol; `anthropic` is also supported.

**2. Agents request a role, not a model.** Each agent node asks the context of its run for the client of its role (`context.client_of(role)`), which `ModelClients` of `khoailanggraph.llm` builds. The roles are those of the workflow definition, see [Data shape: agent roles](docs/DATA_SHAPE.md#agent-roles).

**3. Profiles live in [`backend/config/models.yaml`](backend/config/models.yaml):** `defaults` (model, temperature, retries), `roles` (a role not listed uses the default) and `allowlist` (the models a user may pick). An entry takes its prices and context window from [`model_prices.json`](backend/config/model_prices.json) through `priced_as`, or states them itself; `just prices` updates that file from the public price list of LiteLLM. An entry may also set its own `base_url` and `api_key_env`, the name of the variable that holds its key.

**4. Resolution order** (later wins):

```text
models.yaml defaults and roles
  -> user settings         (chosen in the web app)
    -> project settings
      -> per-run override  (in the request that starts the run)
```

**5. Rules**

- API keys stay on the server. The web app only chooses among the models of `GET /api/v1/models`.
- Changing models or endpoints is a change of configuration, not of agent code.

**6. Usage and cost control**

The application itself enforces the cost limit of each run and the monthly budget of each user. Four rules keep that control in one place, so that it can later move to an LLM gateway between the API and the providers with changes only in `llm/` and the deployment:

1. **One place.** Every model call goes through a usage guard: before the call it checks the cost limit of the run and the monthly budget of the user, after the call it records the usage. `llm/usage.py` declares the guard as a `Protocol`, and the model layer calls it around every model call. The implementation that reads the database is supplied by the runs feature when a run starts, like the other ports; research supplies its own. Nodes, tools and features never check or record usage themselves.
2. **A contract that does not name the enforcer.** A spent budget fails the run with the error code `budget_exceeded`. The early `429 budget_exceeded` when a message is sent or a review is answered is a convenience: clients handle both answers, so the early check can be dropped.
3. **The application records its own usage.** The tokens and the cost of every step come from the provider's response, never from a gateway's figures. They feed the cost limit of the run, `GET /api/v1/me/usage` and the research records.
4. **Every call carries its user and its run.** The config passed to `modules/model_access/` holds the user id and the run id, so that a gateway can charge each call to a user's budget and trace it to a run.

Moving to a gateway then means deploying it, pointing `modules/model_access/` at it, adding a guard implementation that only translates the gateway's refusal into `budget_exceeded`, moving the budget values, and updating the docs. Nodes, features, the API and the web app stay as they are.

## Development

```bash
# backend/
uv run ruff format . && uv run ruff check .
uv run mypy src tests
uv run lint-imports
uv run pytest

# frontend/
pnpm check             # types, lint, format, unit tests
pnpm e2e               # Playwright against the mocks
pnpm e2e:backend       # Playwright against the backend with the scripted model
pnpm screenshots       # screenshots of each screen state, from the mocks
```

Conventions for code, branches and commits are in [CONTRIBUTING.md](CONTRIBUTING.md), and those of the web app in [frontend/CONTRIBUTING.md](frontend/CONTRIBUTING.md).

## Documentation

| Document | Purpose |
|---|---|
| [`docs/API.md`](docs/API.md) | Contract of `/api/v1` |
| [`docs/DATA_SHAPE.md`](docs/DATA_SHAPE.md) | Items, artifacts and links |
| [`docs/architecture/`](docs/architecture/) | System, runtime and agent workflow |
| [`docs/workflow/`](docs/workflow/) | Workflow definitions |
| [`docs/ui/`](docs/ui/) | Design system of the web app |
| [`docs/PLANNING.md`](docs/PLANNING.md) | Goals, decisions, risks and open questions |

## License

Distributed under the MIT License, see [`LICENSE`](LICENSE).
