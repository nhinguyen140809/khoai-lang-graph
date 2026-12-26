# Contributing to KhoaiLangGraph

Thanks for contributing! This guide covers how we work: workflow, conventions, and quality gates.
It applies to all team members and to both the **engineering** and **research** tracks.

> [!NOTE]
> Some tooling referenced here is still being set up (see [`docs/PLANNING.md`](docs/PLANNING.md)).

## Table of Contents

- [Contributing to KhoaiLangGraph](#contributing-to-khoailanggraph)
  - [Table of Contents](#table-of-contents)
  - [Code of Conduct](#code-of-conduct)
  - [Ways to Contribute](#ways-to-contribute)
  - [Development Setup](#development-setup)
  - [Workflow](#workflow)
    - [Issues](#issues)
    - [Branching](#branching)
    - [Commits](#commits)
    - [Pull Requests](#pull-requests)
    - [Code Review](#code-review)
  - [Coding Conventions](#coding-conventions)
    - [General](#general)
    - [Python (backend)](#python-backend)
    - [TypeScript / React (frontend)](#typescript--react-frontend)
    - [API Contract](#api-contract)
  - [Logging \& Errors](#logging--errors)
  - [Testing](#testing)
  - [Research Contributions](#research-contributions)
  - [Documentation \& ADRs](#documentation--adrs)
  - [Security \& Secrets](#security--secrets)
  - [Releases](#releases)
  - [Getting Help](#getting-help)

---

## Code of Conduct

Be kind, be specific, assume good intent.

## Ways to Contribute

- Report bugs - use the **Bug report** issue template
- Propose features - use the **Feature request** template
- Propose or run experiments - use the **Experiment** template
- Improve docs
- Review pull requests (reviewing is contributing!)

## Development Setup

Follow [README -> Getting Started](README.md#getting-started), then:

```bash
just setup          # installs deps + pre-commit hooks
just lint && just test
```

If both pass, you're ready. **Do not skip installing the pre-commit hook**: it formats the staged files before each commit, and CI runs the full checks. `just` lists the other tasks.

## Workflow

We use **GitHub Flow**: `main` is always deployable; all work happens on short-lived branches merged via PR.

```mermaid
gitGraph
    commit id: "main"
    branch feat/42-supervisor-agent
    commit id: "feat: add state"
    commit id: "feat: add nodes"
    checkout main
    merge feat/42-supervisor-agent id: "squash merge PR #43"
    branch exp/51-prompt-ablation
    commit id: "exp: run ablation"
    checkout main
    merge exp/51-prompt-ablation
```

### Issues

- **Every piece of work starts with an issue** (except trivial typo fixes).
- Use labels: `type:*` (`bug`, `feature`, `chore`, `docs`, `experiment`), `area:*` (`backend`, `frontend`, `agents`, `research`, `infra`), `priority:*` (`p0`-`p3`).
- Assign yourself before starting so work isn't duplicated.
- Keep issues small: if it takes more than ~3 days, split it.

### Branching

Format: `<type>/<issue-number>-<short-kebab-description>`

| Type | Use for | Example |
|---|---|---|
| `feat/` | New feature | `feat/42-supervisor-agent` |
| `fix/` | Bug fix | `fix/57-sse-disconnect` |
| `refactor/` | Code change without behavior change | `refactor/60-extract-llm-client` |
| `docs/` | Documentation only | `docs/12-architecture-diagram` |
| `chore/` | Tooling, deps, config | `chore/8-setup-ruff` |
| `test/` | Tests only | `test/70-graph-integration` |
| `exp/` | Research experiment | `exp/51-prompt-ablation` |

Rules:
- Branch from latest `main`; rebase on `main` to resolve conflicts (don't merge `main` into your branch repeatedly).
- Never push directly to `main` (protected branch).

### Commits

We follow **[Conventional Commits](https://www.conventionalcommits.org/)**. No hook checks the message yet: the pre-commit hook only formats the staged files, so the review checks the message.

```
<type>(<optional scope>): <description>

[optional body: what and why, not how]

[optional footer: Closes #42, BREAKING CHANGE: ...]
```

**Types:** `feat`, `fix`, `refactor`, `perf`, `test`, `docs`, `style`, `build`, `ci`, `chore`, `revert`, `exp`
**Scopes:** `backend`, `frontend`, `agents`, `api`, `db`, `research`, `infra`, `deps`

Examples:

```
feat(agents): add supervisor node that routes to specialist agents
fix(api): close SSE stream when client disconnects
exp(research): compare single-agent vs multi-agent on dataset v1
docs: add ADR-0003 on checkpoint storage
```

Guidelines:
- Imperative mood, lowercase, no trailing period, <= 72 characters in the subject.
- One logical change per commit. Commit messages matter less inside a PR since we **squash merge** - but the **PR title** becomes the final commit, so it must follow the convention.

### Pull Requests

1. Keep PRs **small and focused** (aim for < 400 changed lines, excluding generated code / lockfiles).
2. Title follows Conventional Commits (it becomes the squash commit).
3. Fill in the PR template: *what*, *why*, *how to test*, screenshots for UI, linked issue (`Closes #42`).
4. Open as **Draft** early if you want feedback; mark **Ready for review** when CI is green.
5. Self-review your diff before requesting review.
6. **Moves and renames go in their own PR** (e.g. `refactor: move threads into features/`), with only mechanical edits such as import paths. Change the content in a follow-up PR. Git does not record renames; it detects them from content similarity, and because we squash merge, separate commits inside one PR do not help. A move plus heavy edits shows up as delete + add and breaks `git log --follow` / `git blame`. `git mv` is fine to use but does not change this.

**Definition of Done**

- [ ] CI green (lint, type-check, tests, build)
- [ ] Tests added/updated for the change
- [ ] Docs updated (README, docstrings, ADR if architectural)
- [ ] No secrets, no debug prints, no commented-out code
- [ ] API change -> the client and its zod schemas in `frontend/src/shared/api/` updated
- [ ] DB change -> Alembic migration included

### Code Review

**Authors:** respond to every comment (fix, or explain why not). Don't take it personally.

**Reviewers:** review within **1 working day**. Focus on correctness, design, readability, tests - leave style to the linters. Use prefixes to signal intent:

| Prefix | Meaning |
|---|---|
| `blocker:` | Must be fixed before merge |
| `suggestion:` | Worth considering, not required |
| `nit:` | Minor, optional |
| `question:` | Seeking understanding |

Merge strategy: **Squash and merge**, then delete the branch.

## Coding Conventions

### General

- Formatting is automated - don't argue with the formatter.
- `.editorconfig` defines: UTF-8, LF line endings, final newline, 4 spaces (Python), 2 spaces (TS/JSON/YAML/MD).
- Names should reveal intent; avoid abbreviations except well-known ones (`id`, `url`, `llm`).
- Code, comments, commit messages, and docs are written in **English**.
- Comments explain *why*, not *what*.

### Python (backend)

The conventions of the backend, from its tools and layout to naming, dependency injection, agents, errors, versions and migrations, are in [backend/CONTRIBUTING.md](backend/CONTRIBUTING.md).

### TypeScript / React (frontend)

The conventions of the frontend, from its tools to the naming of its files and identifiers, are in [frontend/CONTRIBUTING.md](frontend/CONTRIBUTING.md).

### API Contract

- The backend **OpenAPI schema is the single source of truth**.
- All endpoints live under `/api/v1`. Long-running work is modeled as runs (create, stream, resume, cancel), never as one long HTTP request.
- The path says the major version only, and the prefix is named once in `backend/src/khoailanggraph/api/versions.py`. A route never writes the prefix: a path it returns, such as a `Location` header or the address of a file, comes from the name of the target route (`path_to` of `platform/http/paths.py`). Tests write paths without the prefix, through a client whose base URL holds it.
- A change that adds a field, a route or an optional parameter stays in the current version. A change that breaks clients (a field removed or renamed, a type or a status code changed, a parameter made required) adds a router for the next major version, `v2_router` under `/api/v2`, beside `v1_router`, holding only the routes that change; `v1` keeps serving until its clients have moved, and then its routes are removed. There is no versioning of single routes.
- FastAPI generates the schema from routes and Pydantic models. `just openapi` writes it to `frontend/openapi.json` to look at or to try the codegen; the file is not committed while the API still changes often. Each operation is named `<tag>_<function name>` and states its answer with a model and its errors as `Problem`; a test lists the few answers with no fixed shape (a stream, a file). The errors of an operation come from the guards it depends on, so the schema lists only the errors that the operation can answer with.
- A client generated from that file is planned but not set up yet: `frontend/package.json` has a `codegen` script (openapi-ts, configured in `frontend/openapi-ts.config.ts`) that reads `frontend/openapi.json`, and `frontend/src/shared/api/generated/` is empty. Until then the client and its zod schemas in `frontend/src/shared/api/` are written by hand, and a change of the API updates them in the same pull request.
- Keep the app factory free of side effects (no DB connection at creation; connect in the lifespan) so codegen works without infrastructure.
- Request/response schemas live in the `infrastructure` of a module, one file per topic (`settings_schemas.py`); the page of a list lives in `shared/http/responses/pages.py`, and the error shape in `api/errors.py`.
- The name of a request or response schema says its role, never the name of a domain type: a request body ends in `Body` (`ChangePasswordBody`), a partial update in `Patch` (`UserSettingsPatch`), a response in `Response` (`ProfileResponse`), and a shape nested in a body or a response in `Schema` (`ModelSettingSchema`, `UsageTotalsSchema`). The schemas of `features/` that predate this rule are renamed when their feature moves to a module.
- A field keeps the name the API gives it even where the code calls the concept otherwise: `run_config` of a project and `default_run_config` of the settings hold what the code calls run defaults (`RunDefaults`).
- FastAPI cannot describe SSE payloads on its own. Register the event models from `modules/runs/infrastructure/stores/events.py` as OpenAPI components so the frontend gets generated types for them too.
- Breaking API changes require a `BREAKING CHANGE:` footer and coordination with frontend.
- Streaming endpoints use **SSE** with the event schema defined in [API design: run event stream](docs/API.md#6-run-event-stream).
- Errors follow a single shape (e.g. RFC 9457 Problem Details).

## Logging & Errors

- Backend: [backend/CONTRIBUTING: Logging](backend/CONTRIBUTING.md#logging) and [Errors](backend/CONTRIBUTING.md#errors).
- Frontend: [frontend/CONTRIBUTING: Logging \& Errors](frontend/CONTRIBUTING.md#logging--errors).

## Testing

- **Backend:** [backend/CONTRIBUTING: Testing](backend/CONTRIBUTING.md#testing).
- **Frontend:** Vitest + Testing Library, data-driven tests and Playwright, in [frontend/CONTRIBUTING: Testing](frontend/CONTRIBUTING.md#testing).
- A bug fix PR includes a test that fails without the fix.

## Research Contributions

Research work follows the same PR process, with extra rules for reproducibility.

**Experiment lifecycle**

1. Open an issue with the **Experiment** template: research question, hypothesis, metric, dataset, expected cost.
2. Create branch `exp/<issue>-<slug>` and folder `research/experiments/<YYYY-MM-DD>-<slug>/`.
3. Add `config.yaml` (models, prompts version, temperature, seed, dataset version) and `README.md`.
4. Run via the harness (`just eval research/experiments/<...>/config.yaml`) - not ad-hoc notebook cells.
5. Record results in the experiment `README.md`: **Hypothesis -> Setup -> Results -> Conclusion -> Next steps**, including the git SHA and trace/experiment links.
6. Open a PR; a teammate reviews the method and conclusions (not just the code).

The harness of these steps is not built yet. To measure a change of the agents, such as a prompt, a tool or a limit, use the [evaluation](research/evals/README.md#try-a-change), which is.

**Rules**

- **Reuse product code.** Import graphs from `khoailanggraph.modules.workflow`; add variants via config/parameters, don't fork code into `research/`.
- **Notebooks** are for exploration and figures. Outputs are stripped by `nbstripout` on commit. Promote reusable code to `research/src/`.
- **Data:** small files (< 10 MB) in Git; larger via DVC. Never commit personal or licensed data without permission; document dataset sources and licenses in `research/datasets/README.md`.
- **Cost awareness:** estimate LLM cost before large runs; use caching; note actual cost in the experiment README.
- **Negative results are results.** Record them - they're valuable for the thesis.
- **Literature:** add references to `research/literature/references.bib` with a short reading note.

## Documentation & ADRs

- Update docs in the same PR as the code change.
- Significant technical decisions (framework choice, data model, agent topology, storage) are recorded as **Architecture Decision Records** in `docs/adr/NNNN-title.md` using the template in `docs/adr/0000-template.md`:

  ```markdown
  # NNNN. Title
  - Status: proposed | accepted | superseded by NNNN
  - Date: YYYY-MM-DD
  ## Context
  ## Decision
  ## Consequences
  ## Alternatives considered
  ```
- Meeting notes with the supervisor go in `docs/meetings/YYYY-MM-DD.md` (decisions + action items).

## Security & Secrets

- **Never commit secrets.** Use `.env` (git-ignored) and keep `.env.example` updated with placeholder values.
- `gitleaks` runs in pre-commit and CI. If a secret leaks, **rotate it immediately** and tell the team.
- Report vulnerabilities privately to the maintainers, not in public issues.
- Treat LLM output as untrusted input (prompt injection): validate tool arguments, never execute generated code without sandboxing.

## Releases

- Versioning: [SemVer](https://semver.org/). Pre-1.0 while in development (`0.x.y`).
- `release-please` opens a release PR from Conventional Commits and generates `CHANGELOG.md`.
- Milestones map to capstone checkpoints (e.g. `v0.1.0` = walking skeleton, `v1.0.0` = final defense).

## Getting Help

- Questions about the codebase -> GitHub Discussions or the team chat channel.
- Stuck for more than ~1 hour -> ask. Pair programming is encouraged.
- Unsure whether something needs an ADR or an issue -> it probably does; ask in chat.
