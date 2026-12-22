# Tasks of the repository; `just` lists them. The checks are the steps of the CI workflows.

# The evaluation runs in the environment of the backend.
evals := 'uv run --project ../../backend'

default:
    @just --list

# Install the dependencies of both parts and the git hook that formats staged files.
setup:
    cd backend && uv sync
    cd frontend && pnpm install
    uvx pre-commit install

# Start everything in containers: the database, the API, the worker and the web app.
up:
    docker compose -f infra/docker-compose.yml up --build

# Start the API alone on port 8000, with the variables of backend/.env.
backend:
    cd backend && uv run uvicorn khoailanggraph.main:app --reload --port 8000

# Start the web app alone on port 3000; it sends /api to port 8000.
web:
    cd frontend && pnpm dev

# Lint, format check and type check of every part.
lint: lint-backend lint-evals lint-frontend

lint-backend:
    cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests
    cd backend && uv run lint-imports && uv run deptry src migrations && uv run vulture

lint-evals:
    cd research/evals && {{ evals }} ruff check . && {{ evals }} ruff format --check .
    cd research/evals && {{ evals }} mypy --config-file ../../backend/pyproject.toml khoailanggraph_evals

lint-frontend:
    cd frontend && pnpm typecheck && pnpm lint && pnpm format:check

# Known vulnerabilities of the locked dependencies of the backend.
audit:
    backend/scripts/audit_dependencies.sh

# The schema of the API, written to frontend/openapi.json to look at; the file is not committed yet.
openapi:
    cd backend && uv run python scripts/export_openapi.py

# A new migration of the database, from the difference between the models and the schema.
db-revision message:
    cd backend && uv run alembic revision --autogenerate -m "{{message}}"

# Tests of every part.
test: test-backend test-evals test-frontend

test-backend:
    cd backend && uv run pytest -n auto

# With the scripted model: no key, no cost.
test-evals:
    cd research/evals && {{ evals }} python -m pytest -c ../../backend/pyproject.toml --rootdir . tests

test-frontend:
    cd frontend && pnpm test

# Measure the workflow on the cases of research/evals, such as `just eval check` (see its README).
eval *arguments:
    cd research/evals && {{ evals }} python -m khoailanggraph_evals {{ arguments }}

# Update the published prices of the models in backend/config from the price list of LiteLLM.
prices:
    cd backend && uv run python scripts/sync_model_prices.py

# Format and fix what the tools fix on their own, in both parts.
format:
    cd backend && uv run ruff check --fix . && uv run ruff format .
    cd frontend && pnpm format
