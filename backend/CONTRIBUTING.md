# Contributing to the backend

This guide holds the conventions of the backend: tools, layout, naming, dependency injection, agents, errors, versions, migrations, logging and tests. The workflow (issues, branches, commits, pull requests, review), the API contract and the documentation rules are shared with the frontend and stay in the [root CONTRIBUTING](../CONTRIBUTING.md).

A rule marked **(not in place yet)** describes the target design: the code or the tooling does not follow it today. New code follows it as soon as the part it depends on exists; the mark is removed when the rule is in place.

## Table of Contents

- [Tools](#tools)
- [Layout and dependency rules](#layout-and-dependency-rules)
- [Naming](#naming)
- [Python conventions](#python-conventions)
- [Dependency injection](#dependency-injection)
- [Agents, prompts and tools](#agents-prompts-and-tools)
- [Untrusted content](#untrusted-content)
- [Errors](#errors)
- [Versions](#versions)
- [Database and migrations](#database-and-migrations)
- [Logging](#logging)
- [Testing](#testing)
- [Checks before a pull request](#checks-before-a-pull-request)

## Tools

| Tool | Config |
|---|---|
| Formatter and linter | **Ruff**, `line-length = 100`, the rule sets listed in `[tool.ruff.lint]` of `pyproject.toml` |
| Type checker | **mypy** `--strict`, `warn_unreachable`, the extra error codes `ignore-without-code`, `redundant-expr`, `truthy-bool`, `possibly-undefined`, no explicit `Any` in the application package, Pydantic plugin |
| Import contracts | **import-linter** (`uv run lint-imports`) |
| Tests | **pytest** |
| Dependencies | **uv**: `uv add <pkg>`, `uv add --dev <pkg>`; commit `uv.lock` |
| Vulnerabilities | **uv audit** through `scripts/audit_dependencies.sh` (`just audit`): an advisory without a fixed version is ignored there until a fix is published |

A rule added later starts from the code as it is. A Ruff rule marks each old violation on its line with `# noqa: <rule> - older than the rule`, never for a whole file, so new lines of the same file are still checked; Ruff `RUF100` reports a mark that no longer applies. A rule of `tests/architecture/` keeps its old violations in its baseline in `tests/architecture/baseline/`. Marks and baselines only shrink. The reasons of each rule are in [the foundations doc](../docs/architecture/agent-harness/15-foundations.md#4-lint-và-kiểm-tra-tự-động).

Every suppression names its rule (`# noqa: S603`, `# type: ignore[arg-type]`) and says why on the same line.

## Layout and dependency rules

Current layout and rules, enforced by import-linter in `just lint` and CI:

```text
features/*            -> modules/*, tools, integrations, platform, domain, settings
modules/*             -> tools, integrations, platform, domain, settings  (inside: see below)
api/                  -> features/* (through their package and routers), platform, domain, settings
modules/workflow      -> domain, settings  (no other module; never features/, api/, fastapi, platform.db)
modules/model_access  -> settings
tools                 -> integrations, platform, domain, settings
domain                -> nothing               (standard library and Pydantic only; no I/O, no settings)
```

The evaluation harness is not part of `backend/`, and the backend never imports it. It is [`research/evals/`](../research/evals/README.md) at the root of the repository and runs the workflow through the API of the app, in the same process. From the package it uses only `create_app`, the definition of the workflow, the settings, the clock and the tracing. Renaming a step, a checkpoint, an agent role or a kind of item can break a case; `just eval check` tells.

- **Features don't import each other's internals.** Use the other feature's public service, exported from its `__init__.py`. Cross-feature database links are foreign keys referenced by id, not ORM relationships.
- **Business rules live in the `domain/` of their module:** content schemas, the integrity rules of artifacts, items and trace links, key generation, and domain exceptions. They are pure functions and models: no database, no HTTP, no LangGraph, no settings.
- **No import cycle, at any depth.** Inside every package, two subpackages or modules of the same parent never import each other, directly or through others, also when one side only needs the other for annotations. The contract `acyclic_siblings` in `pyproject.toml` checks it; the imports that close the cycles between the features today are its `ignore_imports`, a list that only shrinks. A type that two modules need from each other moves to a module of its own, as `step_result.py` and `decision_spec.py` of the workflow did.
- **Shared code knows no business.** `shared/` never imports a feature, an agent or a module, and never names a domain object.
- **A module stays under 400 lines.** `tests/architecture/module_size.py` checks it; the modules above it today are in its baseline, which only shrinks.

A third-party library is imported only by the code that adapts it (contracts in `pyproject.toml`, direct imports only). Each contract forbids the library to the whole package and lists the places allowed to import it, so a new package has no access by default; the files outside their place today are listed under "not moved yet", and that part only shrinks:

| Library | Imported only by |
|---|---|
| `langgraph` | The graph walker; today `modules/workflow/requirements_engineering/graph.py` and `routing.py` |
| `langchain_openai`, `openai`, `langchain_anthropic`, `anthropic`, `typesafe_sdk` | The adapter of the provider in `modules/model_access/infrastructure/providers/`; `typesafe_sdk` by the decision layer |
| `langchain_core` | The infrastructure of `modules/model_access/`, which translates the messages of the app (`shared/agents/chat_messages.py`) to those of LangChain |
| `fastapi`, `starlette` | `main.py`, `api/`, `shared/http/`, the routers and request dependencies in the `infrastructure` of each module; today also `modules/execution/infrastructure/background.py` |
| `sqlalchemy`, `alembic` | `main.py`, `worker.py`, `shared/database/`, `shared/http/`, `shared/jobs/`, `shared/security/`, `api/`, the `infrastructure` of each module |
| `pydantic_settings`, `dotenv` | `shared/settings/` |
| `pwdlib` | `modules/accounts/infrastructure/password_hashing.py` |
| `opentelemetry` | `shared/observability/tracing.py` |
| `trafilatura` | `shared/html_text.py` |
| `structlog`, `yaml`, `anyio` | Anywhere but the `domain/` of the artifacts and of the assistant, `shared/types/` and `shared/kernel/` |

Target layout ([target design](../docs/architecture/target-design.md)): one package per module with `domain`, `application` and `infrastructure`; a module imports only the public API of another. The features move to `modules/` one per pull request; `accounts`, `projects`, `documents`, `threads`, `model_catalog`, `artifacts`, `trace_links`, `exports` and `runs` have moved, and the files of the execution of a run sit in `modules/execution/infrastructure` until the executor is split. Inside a module, in place for the modules that moved:

- **`domain`** holds the types and the rules of the module as plain dataclasses, and the repository interfaces (`domain/repositories.py`), which the application calls. An entity with a lifecycle changes only through its own methods (`Project.rename`, `archive`, `restore`, `delete`), and each method checks the state it starts from; when the states are a closed set, the moves allowed from each state are one table beside the entity (`RUN_TRANSITIONS` of `modules/runs/domain/run.py`), and a move that the table does not allow raises `invalid_state` (`409`): a deleted entity takes no change and reads like a missing one (`404`), and a move to the state the entity is in changes nothing. An archived entity is put aside, not frozen: it keeps taking changes to its own fields, and which operations it refuses (a new run, a message, an upload) is decided per operation; none refuses one yet. The application never assigns a field of the lifecycle itself.
- **`application`** holds the operations, one class per group of operations, and the ports it needs from outside (`application/ports.py`): hashing, the rules of the workflow, the data of other modules. The clock and new ids are the shared types `Clock` and `IdSource` of `shared/types/`. It takes them through its constructor and never commits; the caller owns the transaction.
- **`infrastructure`** holds the tables, the repositories over them, the adapters of the ports, the routers with their schemas, and the request dependencies that build the operations over the database session of the request.
- **Contracts** in `pyproject.toml`: the layers inside the module, the domain and the application importing only the shared types (no `platform`, no framework, no database toolkit, no Pydantic; the exceptions are the content models of the artifacts in `modules/artifacts/domain/content/` and the config of a run, which are read from JSON), and `protected`: only the module itself and the composition roots (`api/`, `main.py`) import its inside. Another module or feature reads a module through its package (for example `modules/projects/__init__.py`), which holds only what the domain and the application define and imports no framework, so that the domain and the application of another module may import it; the adapters of the module (its stores and facades over a session, its routes, dependencies and settings) are in `modules/<module>/adapters.py`, which only infrastructure and the entry points import (a `forbidden` contract). The package gives the facade (such as `ProjectsFacade`, built over the database session of the caller with `projects_facade(db)`, so that its reads and writes join the transaction of the caller, which commits) and the types it returns. Code that does not await, such as the run walker, uses the sync facade (`sync_projects_facade(session)`, `sync_documents_facade(session)`, `sync_accounts_facade(session)`). A facade returns what the module knows in its own words; the caller maps it to its own shapes, as runs turns the latest texts of the documents into search hits. The places not moved yet that still read the tables of a module are listed in `ignore_imports` until they move. When two modules must write in one transaction, the module that saves the change declares a port and the other implements it over the same session: the artifacts write the trace links through `TraceLinkStore`, which `SqlTraceLinkStore` of the trace links implements. The trace links build on the items, so they import the artifacts: they read the items through `ItemDirectory` and `ItemAccess`, two interfaces that the artifacts give and `SqlItemDirectory` implements, and the artifacts never import the trace links (a `forbidden` contract). The artifacts and the trace links read the workflow definition only through ports (`WorkflowDocuments`, `WorkflowLinkTypes`, and `KindLayouts` for the exports); the workflow imports no module but the domain of the artifacts, so the runs implement `WorkflowDocuments` (`LatestWorkflowDocuments`) and the composition roots fill both. What the `x-*` keys of a content schema say is derived once, by the owner of the content schemas: the artifacts (`modules/artifacts/domain/kind_layouts.py`, given as `layout_of` by the package of the module, gives the layout of a kind: its fields in order, its title field, whether it is a conversation and the fields with a role) and `modules/artifacts/domain/rules.py` gives a schema with its value lists. A module calls these and never reads an `x-*` key itself. A change of the artifacts goes through `ArtifactUnitOfWork`: it holds the session, the store of the trace links and the documents of the workflow, makes an empty change set, and saves its changes in the transaction of the session, which its owner commits.
- **A module that a lower module needs data from** declares a port and lets the other implement it, so the imports keep one direction. The adapter names the port it implements as its base (see "An implementation names its interface" below). Only the lower module declares a port, so that import keeps the one direction; two modules that each declared a port for the other would import each other. An adapter that the workflow would write for a module lives in the runs or the composition root, since the workflow imports no module. A module that only reads others declares the ports it needs in its own words and adapts the other modules in its infrastructure: the exports read the documents of a project through `ProjectDocuments`, which `ArtifactProjectDocuments` fills from `CurrentDocuments` of the artifacts, and the matrix through `TraceabilityMatrices`, which `TraceLinkMatrices` fills from `Traceability` of the trace links. Another module reaches an adapter of a module through a function of its package that returns the interface (`item_directory(db)`, like `projects_facade(db)`), never through the class of its infrastructure. The modules whose data belongs to a project import `projects`, so `projects` imports none of them: the counts and the status of the runs and the items of a project come through the ports `RunOverview`, `UnfinishedRuns` and `ItemCounts` of `modules/projects/application/ports.py`, one port for each use case that reads them, which runs and artifacts implement and the container wires. The threads read their runs the same way, through `ThreadRunOverview` and `UnfinishedThreadRuns` of `modules/threads/application/ports.py`; a list reads the runs of a whole page of threads in one query per port, never one per thread. Another module reads a project as a `ProjectSnapshot`, which it cannot change, and a route of another module that names a project guards it with `OwnedProjectSnapshot` or `OwnsProject` of the projects package; a thread likewise, as a `ThreadSnapshot` that holds only what other modules read, guarded with `OwnedThreadSnapshot` or `OwnsThread`. A field that the API names otherwise than the domain is renamed in the infrastructure (`PROJECT_API_NAMES`, `api_field_names` of `platform/http/field_names.py`), so the application reports its problems by the names of the domain.
- **A behavior that varies by kind** is a mapping from a closed set to small strategies that the application takes through its constructor, not a branch on the kind: `TEXT_EXTRACTORS` maps each `DocumentFormat` to the extractor that recognizes the bytes of the format and reads their plain text, so a new format is one value of the enum and one entry, and a test checks that every format has one. A port is a `Protocol` that its adapter names as its base, also when it has one method. A `Callable` type (`FileReader`, `Clock`) is for a port that a plain function or a method of an object of another kind fills, and its name is a noun, like the name of any port.
- **Types of the business that several modules share** without one owning them live in the shared kernel, `shared/kernel/` (`AgentRole`, `RunDefaults`, `RunStatus`, `RunEventType`, the ids of the aggregates such as `ProjectId` and `RunId`), each one enum or type that every module and schema uses as it is, never a copy as a `Literal`; the kinds that the workflow lists (`ArtifactKind`, `ItemKind`, `LinkType` of `shared/kernel/workflow_kinds.py`) are `NewType`s of `str`, since only the workflow knows their values. The rest of `shared/` knows no business and never imports the kernel (a `forbidden` contract): `shared/types/` holds the types that know none (`Clock`, `IdSource`, `Language`, `UserId`, the errors), and code that knows none, such as narrowing a loose value (`shared/narrowing.py`), comparing and cutting a text (`shared/text.py`) or reading a file of a package (`shared/package_files.py`), is written there once as functions of one job each, which the modules combine. A rate limit that counts something of a module (the attempts to sign in, the requests that start a run) is counted by that module with `count` of `shared/http/rate_limit.py` under a key prefix of its own.
- **Types that the workflow owns** live in `modules/workflow/domain/`, and the other packages import them from `khoailanggraph.modules.workflow`: the stages (`StageName`, a `NewType` of `str`), and `StepStatus` and `DirectiveSource`, which the workflow sets and the runs keep. Every other package imports the workflow only through that package, never its inside: its `application/` holds the interfaces that the workflow needs from outside and the execution implements, the run context that a step is handed and the result that it returns, and the package also exports the reading of the definition and the graph that the execution walks. Besides the runs, only the execution and the assistant import the workflow. The old `domain/` package only shrinks: what it holds moves into the module that owns it, or into `modules/workflow/domain/` when the workflow owns it; the shape of run defaults in a request and a response is `RunDefaultsSchema` of `shared/kernel/run_defaults_schema.py`. The building blocks of entities that know no domain live there too: an entity that a deletion hides extends `SoftDeletable` and calls `check_not_deleted(message)` in each change, and the changes of a PATCH extend `FieldChanges[Field]`, whose `given` the router reads with `given_fields(body, Field, api_names)` of `platform/http/field_names.py`.
- **Signing in** goes through a sign-in method (`SignInMethod` of `modules/accounts/application/sign_in_method.py`), which turns some credentials into a user; the password (`PasswordSignInMethod`) is one. `SignIn` opens a session for the user that any method identifies, so a passkey or an outside identity provider is a new class of the interface, with the identity it keeps beside the user, and the sessions stay as they are. Registering, changing the password and the sessions are classes of their own (`PasswordRegistration`, `PasswordChange`, `UserSessions`). A new account is made by `AccountCreation`, whichever method it is made for, so a method that creates the account at its first sign-in reuses it. The password of a user is checked by the domain service `PasswordVerifier` only, for signing in and for changing it alike. The token of a session travels in the cookie of `platform/http/session_cookie.py`, which alone reads, writes and drops it.
- **The signed-in user** comes from `shared/http/current_user.py` (`CurrentUser`, `SignedIn`), a `SignedInUser` with the id of the user and of the session. The session middleware reads it through the port `SessionReader`, which accounts implement; the container wires it. A route that needs more of the user asks the module that owns it.

The contracts still to come:

| Contract | Rule |
|---|---|
| Shared | `shared` imports no module |
| LangGraph | Only the execution infrastructure imports `langgraph` |
| Providers | Only the model access module imports `langchain_openai`, `langchain_anthropic` |
| DI | Only `infrastructure/di.py` files, the composition roots and the run and step executions import `dependency_injector` |
| Research | `khoailanggraph` never imports `khoailanggraph_research` |

## Naming

Base rules: `snake_case` for functions, variables and modules; `PascalCase` for classes; `UPPER_SNAKE_CASE` for constants. Names reveal intent; abbreviations only when well known (`id`, `url`, `llm`). A name is as short as its place allows: it does not repeat its class, module or group, and a local variable says what it holds, not its type or a letter of it.

| Kind | Rule | Examples |
|---|---|---|
| Interface (`Protocol`) | A noun for the role; no `Port` suffix, no `I` prefix (`tests/architecture/interface_names.py` checks it) | `CheckpointStore`, `Tracer`, `ModelClient` |
| Implementation | The technology or the way it works first, the interface last; its last word is enough | `LangGraphCheckpointStore`, `SqlEntryRepository`, `OtelTracer` |
| In-memory or fake implementation | `InMemory*` when it really stores in memory; `Fake*` when it scripts behavior. A class of the tests that implements an interface of the application is one of the two (`tests/architecture/suite_layout.py` checks it) | `InMemoryCheckpointStore`, `FakeWorkflowWalker` |
| Decorator | What it adds, then `Decorator` | `BudgetDecorator`, `TransientRetryDecorator` |
| Facade of a module | The module, then `Facade`; it may pass on operations of the module unchanged | `ProjectsFacade`, `SyncDocumentsFacade` |
| Use case in `application` | Verb and object | `StartRun`, `AnswerReview`, `RestoreItem` |
| Command of a `ChangeSet` | Verb and object, no suffix | `AddEntry`, `Supersede` |
| Specification | A statement that is true or false | `RequirementHasStory`, `NoCycle` |
| Repository | Domain object, then `Repository` | `EntryRepository` |
| Run event type | `snake_case`, the thing then its state | `node_start`, `artifact_created` |
| Error code | `snake_case`, the problem, stable once published | `version_conflict`, `output_invalid` |
| Span attribute | OpenTelemetry GenAI semantic conventions | `gen_ai.request.model`, `gen_ai.usage.input_tokens` |
| Key in a definition | `snake_case`, stable across versions | `memory_scope`, `prompt_version` |
| Prompt and tool description file | `<role>.v<n>.md`, `<tool>.v<n>.md` | `analyst.v2.md` |
| Test file | `test_<subject>.py`; a case table `<subject>_cases.py` | `test_links.py`, `links_cases.py` |
| Test function | `test_` and a sentence of the behavior | `test_a_step_that_fails_leaves_no_item` |

**An implementation names its interface.** A class that implements a `Protocol`, a fake of the tests included, names it as its base, as `implements` does in Java: `class SqlProjectRepository(ProjectRepository)`, `class FakeItemCounts(ItemCounts)`. The type checker then checks the class where it is written, and a missing or wrong method fails there instead of at the place that passes the object; the import shows the direction the class depends in. A class of `shared` or `platform` that has the methods of an interface of a module cannot name it, since shared code imports no module: the infrastructure of the module subclasses it and names the interface too (`class OpaqueSessionTokens(OpaqueTokens, SessionTokens)`). A repository is split into its reads and its writes, as `ThreadReadRepository` and `ThreadWriteRepository` are, and a caller depends only on the part it uses (`AccountsFacade` takes a `UserReadRepository`; `UserRepository` extends both parts for the operations that read and write), so that its fakes implement all of what they name. Only what has no class of ours stays structural: a function (`Endpoint` for the function of a route, `GraphNode` for a node as the graph calls it) and a class of a library (`UploadedFile` for the upload of the web framework).

### One word per meaning

A word names one concept in the code, and a concept has one word, in names, parameters, comments and docstrings alike:

| Meaning | Word | Examples |
|---|---|---|
| The assistant writes a message back to a message of the user | reply | `MessageReplies.reply_to_message`, `ReplyJob`, `modules/execution/application/message_replies.py` |
| The user, a persona or a model responds to a question: a review, an interview, a search, the task of an agent loop | answer | the `answers` of a resume, `DecisionAnswer`, `PersonaAnswerOutput`, `StopReason.ANSWERED` |
| A transaction holds the row of a thread, so that the writes of a thread happen one at a time | lock | `lock_thread`, `lock_run`, `lock_owned_run` |
| What a server sends back to an HTTP request, this one or another (a search engine, a web page) | response | `problem_response`, "a missing run responds 404" |
| What a model returns for one call | output | `OutputModel`, `InvalidOutputError`, "an output cut at the length limit" |
| One message of a conversation: of the interviewer or of a persona in an interview, or one call of the model in an agent loop | turn | `interview_turn`, `max_turns`, `LoopOutcome.turns` |
| A file that the user uploads to a project, kept in versions (the user word is Source) | uploaded document | `UploadedDocument`, `UploadedDocumentSummary`, `modules/documents` |

- The uploaded documents keep the word `document` in their contracts: the table `source_documents`, the routes `/documents` and the entity `SourceDocument` of the data shape. The item kind `source_document` of the research corpus is another concept: any source of a corpus, a page that a search found as well as an uploaded document.
- A name that is part of a contract keeps its old word until a change of its own migrates it: the table `assistant_turns`, the job kind `assistant_turn`, the settings `worker_max_assistant_turns` and `llm_answer_max_attempts` (their environment variables are their names), the error code `assistant_failed`, and the field `answer` of the output of the assistant model.
- A vague word names no concept: `part`, `parts`, `info`, `data`, `manager`, `helper`, `util`, `misc`, `stuff`, `thing`, `share`. Name what the value is, with the term of the field: `AppState` and `RunJobDependencies`, not `AppParts` and `WalkParts`.
- A name stays in its bounded context. A feature names its concepts with its own words; its names, parameters and types do not name the concepts of another feature or the caller that uses them, and a function takes the values of its own context, not an object of another feature to read one field of it.

## Python conventions

- **Type hints everywhere:** public functions are fully typed.
- **A named type for every known shape.** No `Any` (mypy `disallow_any_explicit`, Ruff `ANN401`), and no `cast` or `type: ignore` where a check can narrow the type instead; a test counts the three for each module and the counts only go down.
- **A value of a closed set is never bare `str`.** A status, kind, role, type, stage, format or code is a `StrEnum` when the code owns the set, a `Literal` for a small set in one signature, and a `NewType` over `str` when the workflow definition owns the set (kinds, roles, link types). Compare against the enum member or the constant, never a string written in place (Ruff `PLR2004` with no allowed literal types). A test fails on a field or parameter with such a name typed `str`.
- **The statuses of records are enums in the domain of the module that owns them** (`ProjectStatus` in `modules/projects/domain/project.py`, `ReviewStatus` in `modules/artifacts/domain/statuses.py`). A column holds one through `StrEnumType` of `platform/db.py`: the database stores the text and has no `CHECK`; writing a value outside the enum raises before the row is stored. A service turns checked input into the member (`ProjectStatus(body.status)`) at its edge. A branch over several members of an enum is a `match` that ends with `assert_never`; a list that must name every member has a test against the enum.
- **An id has its own type** (`RunId = NewType("RunId", str)`) in the signatures of services and the domain, so two ids cannot be swapped.
- **Pydantic models at boundaries:** API schemas, config, tool inputs, LLM structured output. Plain dataclasses and TypedDicts inside.
- **Async by default for I/O:** routes, database, LLM calls. Never call blocking I/O in async code.
- **Modules:** a feature lives in `modules/<name>/`, with the layers `domain/`, `application/` and `infrastructure/` (tables, repositories, `router.py`, `schemas.py`). Start with fewer files and split as it grows. Routers hold no business logic.
- **Configuration** only through classes of settings, one per concern, each reading the variables named like its fields. The platform keeps its classes in `khoailanggraph.shared.settings` (`AppSettings`, `HttpSettings`, `RateLimitSettings`, `DatabaseSettings`, `LoggingSettings`, `TracingSettings`, `ResearchSettings`, `StorageSettings`, `WorkerSettings`), grouped in `PlatformSettings`; a module keeps the class of its own concern (`AuthSettings` in accounts, `LlmSettings` in model access, `AgentSettings` and `DecisionSettings` in the workflow, `RunSettings` in runs, `UsageSettings` in usage, `AssistantSettings` in the assistant). `Settings` in the composition root holds one of each, and gives each module its class: a route reads the platform settings through `CurrentPlatformSettings` and the class of its module through a key of the module, a job through its dependencies. A value of the environment is a plain field; a value of `config/app.yaml` is marked `InFile("<section>.<key>")` and has no other default. See [where a value lives](#where-a-value-lives). A function that needs one concern takes that class, not `Settings`. A setting with a closed set of values has an enum (`AppEnv`, `LogLevel`, `LogFormat`, `RunExecutionMode`, `DecisionProvider`). No `os.getenv` or `os.environ` elsewhere (Ruff `TID251`).
- **The workflow definition is read through `WorkflowDefinition`.** `latest_definition()` is the version a new run uses and `definition_at(version)` a published one; each holds five sections, `graph`, `documents`, `roles`, `agent_tools` and `run_defaults_rules`. A feature asks it for what it needs (`roles.role_names()`, `graph.checkpoint_names()`, `run_defaults_rules.run_parameter_defaults()`, `run_defaults_rules.run_defaults_problems(...)`, ...) and never reads the JSON or derives these itself; a value that a second feature needs becomes a method there. The functions of `definition.py` that return the parts of the latest version are for the nodes of the workflow, until a run hands them its own version.
- **No policy constants in agent code:** limits, history lengths, retry counts and similar values come from the workflow definition or the settings, not from module constants (see [role spec as data](../docs/architecture/agent-harness/14-role-spec-as-data.md)).
- **Time** is timezone-aware UTC (`datetime.now(UTC)`).
- **Paths** use `pathlib`.
- **Docstrings:** Google style for public modules, classes and functions. Comments explain why, not what.
- **Imports:** absolute (`from khoailanggraph.modules.workflow...`), sorted by Ruff.
- **What the shared code does is not written again.** A text that is too long is cut with `truncate` or `shorten` of `shared/text.py`, a list is paged with `shared/database/paging.py`, and a number of a message or a run comes from `shared/database/numbering.py`. The limits of a run (`max_steps`, `max_cost_usd`) are read through `ExecutionConfig` of `modules/runs/domain/execution_config.py`, never from the dict of the config. `tests/architecture/shared_helpers.py` finds a text cut by hand, a JSON column written or read by hand, a next number taken by hand, a page cut by hand, and a limit of a run read from a dict; the places of today are in its baseline.

### Where a value lives

Take the first line that fits:

| The value | Where it lives |
|---|---|
| A key, or an address, path or mode that differs between deployments | The environment, listed in `.env.example` |
| A choice of a user or a project | The database, with its default in `config/app.yaml` |
| A part of the workflow: steps, options, roles, kinds, their labels | The workflow definition |
| A model, its price or its role | `config/models.yaml` |
| A limit, timeout, retry, interval or budget that somebody would tune while the code stays the same | `config/app.yaml` |
| Everything else | A constant beside the code that uses it |

- What stays a constant: a value fixed by a protocol or another service (an HTTP status, the name of a header), a name that several places share (a header, a key), a message, and a number that is right only together with the algorithm around it.
- In doubt, start with a constant. Move it to `config/app.yaml` when there is a reason to change it alone; a setting that nobody changes is one more thing to read and to test.
- A duration has its unit in the value (`500ms`, `30s`, `15m`, `30d`) and so has a size (`200KB`, `10MB`), so their names have none; the fields have the types `Duration` and `Size`, and code passes a `timedelta` or a number of bytes. Only a plain number that a library or the wire format wants is named `*_seconds` or `*_ms`. Any other unit ends the name (`max_page_chars`, `monthly_budget_usd`).
- A value has one place. A test, a document or another file refers to it and does not repeat the number.
- A key is short and reads together with its group (`research.retry.max_attempts`): it does not repeat the group. A group holds at least two keys.

## Dependency injection

**dependency-injector**, used only at the edges. The process containers are in place: `ProcessContainer` in `composition/process_container.py` holds what both processes build (the model registry, the sync engine, and the dependencies of a run job and of a reply job), and `AppContainer` in `composition/container.py` for the API and `WorkerContainer` in `worker.py` extend it. The run and step containers are not in place yet.

| Container | Lives for | Providers | Examples |
|---|---|---|---|
| `ProcessContainer`, `AppContainer`, `WorkerContainer` | The process | `Singleton`, `Resource` | Settings, engines, session factory, rate limiter, run executor, run dispatcher, model registry, `RunJobDependencies`, `ReplyJobDependencies`, job handlers |
| `RunContainer` | One run | `Factory`, `Singleton`; the run comes in through `providers.Dependency` | Run config, definition version of the run |
| `StepContainer` | One step | `Resource` for the session and the transaction | Change set, read snapshot, task brief |

- A class takes its dependencies as constructor arguments typed with interfaces. It does not import `dependency_injector`, read settings or build infrastructure itself.
- No `@inject` or `Provide[...]` in application code. Containers are read only by the composition roots, the run and step executions, and the API dependencies. An import-linter contract lets only the composition roots import `dependency_injector`.
- Each module declares its providers in `infrastructure/di.py` (not in place yet: the modules do not exist). Each entry point (API, worker, eval, script) has one composition root that assembles them; the eval and the scripts have none yet.
- The run execution creates a `RunContainer` per run; the step execution creates a `StepContainer` per step and calls `shutdown_resources()` when the step ends (not in place yet).
- An async `Resource` turns every provider that depends on it into one that returns an awaitable, so the async engine is a `Singleton` that the lifespan of the app disposes.
- A guard that returns nothing is a mark on a router or a route, not a parameter: `dependencies=[OriginCheck]` on the version router, `dependencies=[me.SignedIn, RequestOfUserLimit]` on the group of routes for a signed-in user (the limit of all the requests of a user), `dependencies=[rate_limit.AuthAttempt]` on a route that takes a password. A new feature router joins the signed-in group in `api/router.py`; only the routes that open or close a session are outside it. A route that reads the user still takes `CurrentUser`, and the request finds the user once.
- A resource that a route names by its id is found for its owner by a dependency of its feature, never in the body of the route: a route that reads the row takes its type (`OwnedProject`, `OwnedRun`, `OwnedItem`, ...), one that only needs the check is marked `dependencies=[OwnsProject]`. Another user's id gets 404 like a missing one. `tests/test_api_route_guards.py` checks that every id of a resource in a path goes through one.
- A route whose request may be repeated with an `Idempotency-Key` takes `Idempotent`: it responds to a repeat with `replay()` and keeps its response with `remember()`, in the transaction of its work.
- A guard declares the errors it responds with by `@raises(...)` of `shared/http/guard_errors.py`, for every method or for some; the schema of each operation lists the errors of its guards and `422` when its parameters or its body can be refused (`api/openapi.py`). A route adds `@raises(...)` for every error that its body or the services it calls raise, such as `409 invalid_state` when no review allows edits. The suite checks each error it sees against the schema (`tests/support/documented_errors.py`): an error that a test gets and the schema of its operation does not list fails that test.
- Each feature router groups its operations under one tag of the schema.
- FastAPI routes take services through `Depends` with a function that reads a value of the state of the app by its `AppKey`, for example `ServedModels` of the `model_catalog` module reads `MODEL_REGISTRY`. The module that uses a value declares its key with the type of the value; `keep_container` in `composition/container.py` provides each key from a provider of the container, so a value comes back with its type and no name is looked up as a string. A module declares one key for all the ports that the root fills for it, a frozen dataclass such as `ProjectPorts` under `PROJECT_PORTS`, not one key per port: the root builds it with its constructor, so a port left out fails the type check instead of a request.
- Unit tests build classes directly with fakes; integration tests use `container.override(...)` with in-memory implementations.
- Registries are `Singleton` providers of the `AppContainer`, never module-level singletons.
- Interfaces exist where there are at least two implementations, counting an in-memory or fake one used by tests or eval.

Until the run and step containers exist, the same rule holds with plain functions:

- The typed state of the app, `AppState`, is kept and read in `shared/http/app_state.py` only, its values each under an `AppKey` that names its type.
- A module builds what its routes need in its `dependencies.py`: `Documents` with the store of the files and a `TextReading` (the text extractors, the most characters a document keeps and, when a worker reads the text of some formats, the text queue), `UploadReader` with the size limit of an upload, `RunPolicy` with the user, the run settings and the model registry. The route names the dependency it needs and never sees the settings.
- Code that calls a model is given `ModelClients`, which gets the model registry of the process and the settings of the models through its constructor and builds its own models. Each run and each message for the assistant has its own; the registry is read once per process.
- A run job takes `RunJobDependencies` and a reply job takes `ReplyJobDependencies` (`modules/execution/infrastructure/job_dependencies.py`): the settings groups each of them reads, the model registry and, for a run, what builds its search, never the whole `Settings`.
- `tests/architecture/settings_access.py` checks this; its baseline is empty.

The run executor hands a graph one typed `RunContext` (`run_context.py` of the graph), which LangGraph passes to every node as the context of the run. What a node needs besides the state is a field of it, with its type; nothing is looked up by name in `config["configurable"]`.

## Agents, prompts and tools

- **Graphs:** today one graph per package under `modules/workflow/<graph_name>/` (`state.py`, `nodes.py`, `graph.py`, `prompts/`). Target (not in place yet): nodes split by role and the graph built from the workflow definition.
- **State** is explicitly typed with annotated reducers, and kept minimal: no lists of item references that can be read from the store.
- **Nodes** take state and return a partial update. Side effects go through injected interfaces, so nodes are unit-testable.
- **Prompts live only in versioned `.md` files** (`prompts/<role>.v<n>.md`). Python code holds no text that is sent to a model. A text that is not the whole prompt of a role, such as the task of one call, has a name that starts with an underscore (`prompts/_<name>.v<n>.md`); any package reads it with `load_text` of `shared/prompt_files.py` and puts the values in with `fill`. A change of a prompt is a new file version, selected through the definition; a file that a run has used is never edited. `tests/architecture/model_text.py` finds the messages whose words are in the code; those of today are in its baseline.
- **Models:** call a model only through a `ModelClient` (the interface of `shared/agents/model_client.py`, which `CheckedModelClient` of the model access implements over a `ChatModel`, the port that its LangChain adapter fills). A step of the workflow asks its run context (`context.client_of(role)`), whose `RunModelClients` the execution fills with `HookedModelClients`: the model that the run chose for the role, every call counted for the run; the workflow never imports the model access. Another entry point takes it from the `ModelClients` that `model_access.adapters.model_clients` builds (`of_role`). Never instantiate a provider client in a node. Name every field of the answer that takes a value of a list as a `ClosedField`, so that a wrong value goes back to the model; never map it to a near one in code. Roles and their models are in `backend/config/models.yaml`.
- **A new search source** is a class in `shared/search/engines/` with one method, `find`, which turns one query into `SearchHit`s and raises what goes wrong. Pauses, deadlines, failures, shorter queries, the domain and title filters, page texts, fallbacks and ranking exist already in `shared/search`. Add the engine to its group in `tools/document_search.py`, its limits to `config/app.yaml`, and a case to `tests/test_search_engines.py`.
- **A new kind of document** is a key of the value list `source_type` and an entry of `KINDS` in `modules/workflow/requirements_engineering/document_kinds.py`: the groups of sources it is searched in and, for each language, the words it usually carries and the sites where people write it. The sites are a hint: the whole web is always searched next to them. A test fails when one of the two is missing.
- **A change of the routing is measured**: `scripts/measure_routing.py` sends the requests of `evals/routing_requests.json` to the intent router and counts how many go to the right step and name the right items. It calls the model once for each request and runs no workflow. A request that was routed wrong is added to that file, with the step and the items it should have had; `tests/test_routing_requests.py` checks each entry without a model.
- **A change of the assistant is measured**: `scripts/measure_assistant.py` sends the messages of `evals/assistant_messages.json` to the assistant, which reads a sample project with its real tools, and counts the right kinds, reads, words and commands. It calls the model two or three times for each message. A message that was answered wrong is added to that file; `tests/test_assistant_messages.py` checks each entry without a model.
- **A change of the search is measured**, not guessed: `scripts/measure_search.py` asks the topics of `evals/search_topics.json` before and after it. It calls the real sources and uses the Tavily quota (one or two searches for each topic). With `--grade` the model also says in how many of the pages people speak.
- **Provider-neutral:** use the common LangChain interfaces. A provider-specific feature is isolated in the model access module behind a capability flag.
- **Tools:** typed inputs (Pydantic), descriptions in versioned files (the model reads them), errors returned to the model with a code and a hint (see [Errors](#errors)), timeouts on external calls.
- **Guard rails:** limits come from the definition; handle tool errors; never let an exception end a stream silently.
- **Every graph has** a unit test with a fake LLM and a Mermaid diagram in `docs/architecture/agents/`.

## Untrusted content

Uploaded documents, web pages and search results are untrusted, and so is agent output derived from them ([design](../docs/architecture/agent-harness/16-prompt-injection.md)).

- Untrusted text is always placed in a data tag that names its source (`<document source="SRC-001">`); a closing tag inside the text is escaped first (the tag is in place for the stakeholder miner; escaping is not in place yet).
- Routing, reviews and limits never read untrusted text (not checked yet).
- A role writes only the kinds listed in its `output`; it does not supersede or delete items of other roles unless the definition allows it (not in place yet).
- A quote must appear word for word in its source (not in place yet).
- A network tool takes structured arguments only: a search query from the plan, a page by `hit_id`. No tool takes a free URL from the model (not in place yet).
- No secret, token or data of another user goes into a prompt.

## Errors

- Every error code is defined once, in `khoailanggraph.shared.types.errors`: `ErrorCode` lists the codes, `ERRORS` gives each one the layers of a run where it appears and its title ([design](../docs/architecture/agent-harness/18-error-codes.md)). The domain and the application raise codes and never know HTTP: the HTTP status of each code that a request can fail with is in `api/error_statuses.py` (`HTTP_STATUSES`), which only the error handlers and the OpenAPI schema read. A route names its success status with `http.HTTPStatus`, never a number. Code never writes an error code as a string literal; a test checks the registry against the tables of [API.md](../docs/API.md#errors) and the runtime doc, so a new code goes into the registry and the docs in the same pull request.
- Raise an `AppError` by its code: use the helper named after the code (`not_found(...)`, `field_invalid(field=..., message=...)`, `invalid_state(...)`), or `AppError(ErrorCode.X, detail)` for a code raised in one place only. Add a helper when a code is raised in a second place.
- The words of an error (`detail`, the message of a field problem) are constants in the `messages.py` of the module, of `shared/http/` or of `api/`; a text built at run time goes into `msg` first. A file imports the module and writes `messages.RUN_NOT_FOUND`, not each name (`tests/architecture/message_imports.py` checks it). Services and routers raise errors, never build responses: `api/errors.py` turns every error into Problem Details (RFC 9457), with `type` built from `PROBLEM_TYPE_BASE_URL` and the code.
- The exceptions of the integrity rules (`modules/artifacts/domain/errors.py`) are `AppError`s with their own codes; a broken integrity rule names its `RuleName`.
- Not in place yet: tool and LLM error codes, `retryable`, and a message table with translations.
- Messages shown to users come from the message table, not from code.
- Do not catch `Exception` broadly; catch what you can handle and let the rest reach the step guard.

## Versions

([design](../docs/architecture/agent-harness/17-version-changes.md))

- A run keeps the definition version it started with; prompts, tool descriptions and limits are read from that version, not the latest one (not in place yet: today nodes read the prompt version of the latest definition).
- A new definition version that drops a kind or a link type in use declares its `migrations` (not in place yet).
- A change of the workflow state that removes or changes a field adds an upcaster and a fixture checkpoint of the previous version (not in place yet).

## Database and migrations

- Every schema change ships with an **Alembic migration** in the same pull request (`just db-revision "add threads table"`).
- Migrations are reversible (`downgrade` implemented) and reviewed carefully.
- Never edit a migration merged to `main`; add a new one.
- **Expand, then contract:** add a nullable column or a new table first, backfill, and drop the old column in a later pull request. Do not rename a column in one step: the API and the worker may run two versions of the code during a deploy.
- A `*_json` column is written with `json_bytes` and read with `read_object` or `read_list` of `shared/database/json_bytes.py`. To change it, read it, change what was read, and assign the result of `json_bytes`.

## Logging

- `structlog` only (`logger = get_logger(__name__)`). No `print()`.
- Log events with context, not sentences: `logger.info("tool_called", tool=name, thread_id=tid, latency_ms=ms)`.
- Levels: `DEBUG` (dev detail), `INFO` (business events), `WARNING` (recoverable), `ERROR` (failed operation), `CRITICAL` (service down).
- Every log line carries the id of the work it belongs to. The API middleware binds `request_id`: the value of the `X-Request-ID` header when it is 1 to 128 letters, digits, `.`, `_` or `-`, else a new id; the response sends it back in the same header. The run executor binds `run_id` while it walks a run. To add context, use `structlog.contextvars.bound_contextvars` instead of passing the id to each call.
- `LOG_LEVEL` and `LOG_FORMAT` (`console` or `json`) set the lines; `shared/observability/logging.py` configures logging once when a process starts.
- Never log API keys, tokens, passwords, or full user content in production.
- LLM calls and agent steps are traced apart from application logs ([tracing design](../docs/architecture/agent-harness/05-tracing-design.md)).

## Testing

- `pytest`. Unit tests use fake LLMs; tests are deterministic and free.
- Tests that call real LLMs are marked `@pytest.mark.llm` and left out of the default CI run.
- Cases that share one flow and differ only in data are one parametrized test over a case table (`tests/support/params.py`); a large table lives in `<subject>_cases.py`.
- A test file imports no other test file: what two test files share (helpers, fixtures, fakes) lives in `tests/support/`. `tests/architecture/suite_layout.py` checks it, and its baseline is empty.
- A behavior that is planned but not built yet is a test marked `xfail(strict=True)` with the reason, written before the code ([test strategy](../docs/architecture/agent-harness/09-test-strategy.md)).
- `tests/model_requests/` holds the first request of each kind that the requirements workflow and the assistant send to the model: prompt, context and the schema of the answer. A refactor keeps these files unchanged. A change of agent behavior updates them in the same commit with `uv run pytest tests/test_model_requests.py --update-snapshots`, together with the tests of the new behavior and the eval comparison.
- Coverage target: at least 80% for the `application/` of each module, `modules/workflow/` and `shared/search/`.
- The CI measures the coverage and comments it on the pull request, with the changed lines that no test runs. No minimum is checked. To see it on your machine: `uv run pytest -n auto --cov --cov-report=json`, then `uv run python scripts/coverage_report.py coverage.json`.
- A bug fix includes a test that fails without the fix.

## Checks before a pull request

- Ruff check and format on the changed files; mypy when types change; `uv run lint-imports` when imports change.
- The tests of the folders touched.
- A change of agent behavior has the eval comparison of the [migration plan](../docs/architecture/agent-harness/08-migration-plan.md#15-checklist-cho-mỗi-pr).
- Comments hold no requirement ids or doc paths.
