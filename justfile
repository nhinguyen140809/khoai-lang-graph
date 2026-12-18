# Tasks of the repository; `just` lists them. The checks are the steps of the CI workflows.

default:
    @just --list

# Install the dependencies of both parts and the git hook that formats staged files.
setup:
    cd backend && uv sync
    cd frontend && pnpm install
    uvx pre-commit install

# Lint, format check and type check of both parts.
lint: lint-backend lint-frontend

lint-backend:
    cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests
    cd backend && uv run lint-imports && uv run deptry src migrations && uv run vulture

lint-frontend:
    cd frontend && pnpm typecheck && pnpm lint && pnpm format:check

# Unit tests of both parts.
test: test-backend test-frontend

test-backend:
    cd backend && uv run pytest

test-frontend:
    cd frontend && pnpm test

# Format and fix what the tools fix on their own, in both parts.
format:
    cd backend && uv run ruff check --fix . && uv run ruff format .
    cd frontend && pnpm format
