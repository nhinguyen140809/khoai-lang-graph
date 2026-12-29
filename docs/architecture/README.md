# Architecture

Diagrams of the system, from the outside in, followed by where it runs.

## Contents

- [Architecture](#architecture)
  - [Contents](#contents)
  - [1. Method](#1-method)
    - [Diagram files](#diagram-files)
  - [2. System context](#2-system-context)
  - [3. Building blocks](#3-building-blocks)
  - [4. Backend modules](#4-backend-modules)
  - [5. Agent workflow](#5-agent-workflow)
  - [6. Deployment](#6-deployment)
    - [Production](#production)
    - [Local development](#local-development)
  - [7. Database](#7-database)
    - [Artifact storage](#artifact-storage)
    - [Workflow vocabulary](#workflow-vocabulary)
    - [Relational or graph database](#relational-or-graph-database)
    - [Other choices](#other-choices)
  - [8. Not covered here](#8-not-covered-here)
  - [9. Open points](#9-open-points)
  - [10. Review checklist](#10-review-checklist)

---

## 1. Method

The structure diagrams follow the building block view of arc42 (the C4 model calls the same levels context, container and component), and are tech-neutral: they show what each part does, not what it is built with. Technology appears only in the deployment diagrams. One behavior diagram, two deployment diagrams and one database diagram complete the set. The table maps them to the views of the 4+1 view model.

| Diagram | Level | 4+1 view | Question it answers |
|---|---|---|---|
| [System context](#2-system-context) | Context | Logical | Who uses the system and what does it depend on |
| [Building blocks](#3-building-blocks) | Building blocks, level 1 | Logical | Which separately running parts make up the system |
| [Backend modules](#4-backend-modules) | Building blocks, level 2 | Logical, development | How the backend code is divided and which module may import which |
| [Agent workflow](#5-agent-workflow) | - | Logical (behavior) | Which agents run in which order, and where the user decides |
| [Deployment: production](#production) | Deployment | Physical | Which process runs on which machine and over which protocol they talk |
| [Deployment: local development](#local-development) | Deployment | Physical | The same, on a developer machine |
| [Database](#7-database) | - | Logical (data) | Which tables exist and how they reference each other |
| [Execution classes](execution-classes.md) | Building blocks, level 3 | Logical, development | Which classes execute a run and in which layer each belongs (target of a refactor, not implemented yet) |
| [Runtime](runtime.md) | Runtime | Process | How a run starts, pauses, loops and ends; what happens to a message sent during a run; what happens when something fails or the process stops |

### Diagram files

Every diagram is a `.drawio.svg` file in [`diagrams/`](diagrams/). The file is an SVG image and also holds the editable draw.io model.

The database diagrams in [`diagrams/database/`](diagrams/database/) are the exception: plain SVG images rendered from [`database.dbml`](database.dbml) by the script in [`scripts/db-diagram/`](../../scripts/db-diagram/). They are not edited by hand.

| Task | How |
|---|---|
| View | Open the file, or read this page |
| Edit | Open the file in VS Code with the Draw.io Integration extension, or in the draw.io desktop app, then save. The image is updated on save |
| Add a diagram | Create `diagrams/<name>.drawio.svg` and add a section to this page |
| Update the database diagrams | Edit `database.dbml`, then run `pnpm install` and `pnpm render` in `scripts/db-diagram/` |


## 2. System context

![System context](diagrams/system-context.drawio.svg)

| Element | Type | Role |
|---|---|---|
| User | Person | Describes a product idea, answers review checkpoints, edits and exports the requirements |
| Researcher | Person | Uses the web app like a user to run the workflow and inspect runs, and also runs the same workflow on datasets to measure quality, cost and latency |
| KhoaiLangGraph | Software system | The multi-agent requirements engineering assistant |
| LLM providers | External system | Chat models reached over HTTPS; a local model server is also possible |
| LLM tracing tool | Supporting system | Stores a trace of every agent step. Self-hosted, operated by the team |

Besides the web app, the researcher runs experiments on datasets through the evaluation harness, which imports the agent workflow as a library instead of calling the API, see [Backend modules](#4-backend-modules).

## 3. Building blocks

![Building blocks](diagrams/building-blocks.drawio.svg)

| Building block | Responsibility |
|---|---|
| Web app | Chat, workflow graph, artifact panel, settings. Holds no business logic; draws the workflow and the artifacts from data the API provides, see [Web app](web-app.md) |
| API application | REST and event stream API; authentication; runs the agent workflow as background tasks, or hands it to separate workers; calls the LLM providers |
| Database | Application data, run events, workflow checkpoints, vectors |
| File storage | Exported documents and uploaded files |

Rules visible in the diagram:

- The web app is the only client of the API. It reaches the API under `/api/v1` on the same origin, with an httpOnly session cookie.
- One event stream per run carries tokens, agent steps, artifact changes and review requests to the web app.
- The workflow writes its events to an event log in the database, and the stream endpoint reads the log. The workflow never writes into an HTTP response, so a closed browser does not stop a run and a reconnecting client gets the events it missed.
- The stream to the browser and the call to an LLM provider are separate connections. A provider call lasts for one model response; no provider call is open while a run waits for the user.

## 4. Backend modules

The API application is one deployable unit (a modular monolith). This diagram shows its internal modules and the allowed import directions.

![Backend modules](diagrams/backend-modules.drawio.svg)

This section describes the code as it is. The target structure (modules cut by function, each split into domain, application and infrastructure) is in [Target design](target-design.md), and the target of the agent harness with the migration plan is in [Agent harness](agent-harness/README.md). The diagram above predates both and shows the intended import directions of the current packages.

| Module | Responsibility |
|---|---|
| `api/` | Mounts the feature routers under `/api/v1`; finds the user of a session, limits the requests of a user, and turns every error into a response |
| `modules/` | One package per business feature: `accounts`, `projects`, `threads`, `documents`, `artifacts`, `trace_links`, `exports`, `runs`, `execution`, `model_catalog`, `model_access`, `workflow`, `assistant`. Each holds `domain/`, `application/` and `infrastructure/`, an `adapters.py` that the infrastructure and the entry points import, and folders inside a layer for the files of one responsibility (for example `runs/infrastructure/stores/`). `execution/` walks the workflow graph and saves the state after each step, and `assistant/` answers a message about the app beside the workflow |
| `modules/workflow/` | The workflows (the folder `agents/` of the diagram): `requirements_graph/` (graph, nodes, routing, state, prompts, output models and the versioned definition, in folders by topic) and `assistance/` (the definition and the prompt of the assistant), see [Workflow definitions](../workflow/README.md); `definition/` holds the definition schema, the catalogs and the guide, and `prompts/` the loader of the prompts and their common settings; `infrastructure/` serves the definition and the catalog of acts over HTTP |
| `modules/model_access/` | The only place that creates chat models: resolves an agent role to a provider and model from `config/models.yaml`, and computes the usage and cost of a call from the tokens the provider reports. The cost limits are checked by the run executor before each call |
| `composition/` | The composition roots: the containers of the API and of the worker, the registry of the tables, the adapters that fill a port of one module with what another provides, and the builder of the search of a run |
| `modules/artifacts/domain/` | Business rules that need no infrastructure: content schemas of the artifact kinds and item kinds (`content/`), integrity rules of artifacts, items and trace links, key format, domain errors. Imports no other module |
| `shared/` | Code that knows no business, one package per concern: `types/` (the error of the API, the ids and the closed sets that several modules share), `observability/` (logging and tracing), `agents/` (the loop of the agents and the client of a model), `search/` (the web and paper search), `settings/` (one class per concern), `database/` (engine, session, the origin of an edit, JSON columns, paging, numbering), `time/`, `ids/`, `texts/`, `files/` and `quantities/` (the clock, the ids, text helpers, the files kept on disk and sizes with units), `entities/` (soft deletion and partial changes), `kernel/` (the few business types that several modules show), `http/` (the session of a request, idempotent requests, the state of the app, the pages and errors of a response), `security/` (the counting of the rate limits) and `jobs/` (the job queue and its worker) |

The [evaluation harness](../../research/evals/README.md) (`research/evals/`) runs the workflow on written cases and compares a change with the baseline; the larger design for the research track is in [Experiments](experiments.md) and not built yet; `notebooks/` holds the notebooks of the demonstration and of a benchmark run.

Reading the diagram: a solid arrow means "may import", and the dashed arrow means `tools/` (now `shared/search/` and the builder in `composition/`) imports only the port interfaces of the workflow. `domain/` (now the `domain/` of each module) and `settings/` (now `shared/settings/`) are imported by almost every module, so their arrows are not drawn; the exact rules are in the next list.

Rules visible in the diagram:

- `modules/workflow/` imports the domain of the artifacts and `shared/` only. It never imports `api/`, another module or the database session, so the workflow runs without the API.
- `research/`, once built, uses the same `modules/workflow/`, `modules/model_access/` and `shared/search/` as the product, so no agent code is duplicated.
- `modules/artifacts/domain/` imports no other module and does no input or output. Its models and rules are plain functions over data, so they are tested without a database, a model or the workflow runtime. The workflow uses its models as the output format of an agent, and the artifact feature uses the same models and rules to validate what is saved, so the two cannot disagree. The schemas are listed in [Content schemas](../schemas/README.md), the rules in [Data shape: integrity rules](../DATA_SHAPE.md#integrity-rules).
- The workflow runtime is part of the application layer, not hidden behind an interface: `modules/workflow/` describes the graph as data (`graph_blueprint.py`, built from the definition, with `routing/next_node.py` choosing the next node) and `modules/execution/` turns it into the LangGraph graph (`langgraph_graph.py`). The pauses at the review points, the saved state and the retries are made by the run executor in `modules/execution/`, not by the persistence of LangGraph (issue #131). Only the business rules are kept free of it.
- The composition root builds the search of a run from the settings (`composition/document_search.py`), and the run executor hands it to the workflow through the run config when a run starts.
- A module does not import the inside of another module; it imports what the package of the other module exports. This rule is not drawn; the protected contracts of import-linter check it, and each lists the imports not split yet.

The layer order, the purity of the `domain/` of each module and the independence of `modules/workflow/` from `api/` and the other modules are checked by the import-linter contracts in `backend/pyproject.toml`, which CI runs with `lint-imports`; the layer contract has no exceptions. See also [backend Contributing: layout and dependency rules](../../backend/CONTRIBUTING.md#layout-and-dependency-rules).

## 5. Agent workflow

One workflow graph covers the whole requirements engineering process: elicitation, analysis, specification, validation.

![Agent workflow](diagrams/agent-workflow.drawio.svg)

| Node | Kind | Produces |
|---|---|---|
| `planner` | LLM agent | Elicitation plan |
| `persona_generator` | LLM agent | Personas |
| `checkpoint_personas` | Human review | Decision on the personas |
| `interviewer` | LLM agent | Interview questions |
| `persona_agent` | LLM agent | Interview answers, as one persona |
| `analyst` | LLM agent | Raw requirements, analyzed requirements, latent needs, assumptions, ambiguity issues, conflicts |
| `rework_elicitation` | Control | Rework directive for another interview round |
| `checkpoint_analysis` | Human review | Decision on the analysis |
| `requirement_engineer` | LLM agent | Requirement specification |
| `checkpoint_spec` | Human review | Decision on the specification. The proposed architecture labels this node `checkpoint_analysis` too; it is named separately here |
| `backlog_manager` | LLM agent | Product backlog |
| `validator` | LLM agent | Validation report |
| `intent_router` | LLM agent | Directive that sends a message the user sent to the node that should handle it |

The node names, agent roles and checkpoint options in this section are those of workflow definition version 1. An experiment that changes them publishes a new definition version; the database and the API stay as they are, see [Workflow vocabulary](#workflow-vocabulary).

Reading the diagram: blue boxes are LLM agent nodes, orange boxes are human review checkpoints where the run pauses, and the grey square box is a control node. Dashed arrows are assumed and listed in [Open points](#9-open-points); every other node and arrow is taken from the proposed architecture.

Behavior:

- **Interview loop.** `interviewer` and `persona_agent` alternate until the turn limit is reached for the persona, then the next persona is interviewed. When all personas are done, the workflow moves to `analyst`.
- **Automatic rework.** When the analyst's result is not OK, because issues need a stakeholder's answer, `rework_elicitation` writes a directive and the interview continues with the personas it names. When it is OK, the run goes to the analysis checkpoint.
- **Human review.** At a checkpoint the run pauses and waits for the user. At the analysis checkpoint the user accepts, which moves on to the requirement engineer; rejects with re-analyse, which runs the analyst again; or rejects with re-interview, which goes through `rework_elicitation` back to the interview. At the specification checkpoint, OK moves on to the backlog manager and not OK sends the specification back to the requirement engineer.
- **Incremental intent.** A message the user sends while the run works is taken in at the next safe point, after a node finishes: the intent router decides which node should handle it and the run continues there. A later run of the thread starts at the intent router; only the first run of a project starts at the planner. The diagram draws these entries and five of the seven targets of the router, all but `corpus_builder` and `persona_generator`; the entry into the router after any node, when messages are pending, is not drawn. See [Runtime: messages during a run](runtime.md#5-messages-during-a-run).
- **Limits.** The number of personas, turns per persona and rework loops are bounded by the run configuration.

Prompt and cost rules that apply to every LLM agent node:

- Each agent role has a fixed prompt beginning (tool definitions, role instructions) and receives the changing state after it, so that repeated calls of the same role reuse the provider's prompt cache. The rules are in [Data shape: prompt view of an item](../DATA_SHAPE.md#prompt-view-of-an-item).
- A node gets the current artifacts it needs, not the message history of the whole run. The interview is the exception: `interviewer` and `persona_agent` receive the transcript of the persona being interviewed, which only grows at the end.
- Token usage, including tokens read from and written to the prompt cache, is recorded for every step.
- After a failure or a retry request the workflow continues from the saved checkpoint, so the LLM calls of earlier steps are not made again.

The state fields each node reads and writes are listed in [Data shape: what each node reads and writes](../DATA_SHAPE.md#what-each-node-reads-and-writes).

## 6. Deployment

### Production

This diagram shows the baseline the repository is planned around: one Linux host running every service with Docker Compose behind a reverse proxy.

![Deployment: production](diagrams/deployment-production.drawio.svg)

| Node | Responsibility | Technology | Listens on | Persistent data |
|---|---|---|---|---|
| Web browser | Runs the web app; holds the session cookie | - | - | - |
| Reverse proxy | Single public entry: terminates TLS, routes `/` to `web` and `/api` to `api` | Not chosen yet | 443, public | TLS certificates |
| `web` | Serves the pages and static files of the web app | Next.js server | 3000, internal | None |
| `api` | Handles API requests; without separate workers, also runs the agent workflow, in one process | FastAPI on Uvicorn | 8000, internal | None |
| `worker` | Runs the agent workflow and answers with the assistant, with `RUN_EXECUTION=worker`; any number of processes. Not drawn in the diagram | The Python package of `api`, started as a worker | - | None |
| `db` | Stores application data, run events and workflow checkpoints | PostgreSQL with pgvector | 5432, internal | Volume with the database files |
| Object storage | Stores exported and uploaded files | MinIO | 9000, internal | Volume with the stored files |
| Tracing | Stores and shows a trace of every agent step | Langfuse and its own data stores | Internal | Its own volumes |
| LLM provider APIs | Generate model responses | External service | Reached by outbound HTTPS | - |

The ports are the defaults of each product and can change in the Compose file.

Constraints that follow from this layout:

- **Same origin.** The browser reaches the web app and the API through one host name, so the session cookie is sent on every API and event stream request and no cross-origin configuration is needed.
- **Runs in the API process.** By default a run executes inside the API process that took its request. The process owns the job of the run in the table `jobs` and keeps renewing that claim, so several API processes may share one database and none of them touches a run that another one walks. A stop, a crash or a deploy ends the steps in progress; once the claim of the stopped process runs out, an API process takes the run over and goes on from the last step that ended, as a worker does. A planned deploy waits, up to a configured time limit, for steps in progress to finish before stopping. The full table is in [Runtime: failures, cancellation and restarts](runtime.md#7-failures-cancellation-and-restarts). With separate workers nothing of a run is in the API process.
- **Long-lived responses.** The reverse proxy must not buffer or cache the event stream and must allow connections that stay open for minutes. The API sends a heartbeat every 15 seconds so that an idle stream is not closed while a run waits.
- **HTTP/2 to the browser.** Over HTTP/1.1 a browser opens about 6 connections per host, so several tabs with an open event stream block further requests. The reverse proxy serves HTTP/2.
- **Separate workers.** With `RUN_EXECUTION=worker`, which the Compose stack sets, the runs execute and the assistant answers in `worker` processes, fed by the table `jobs`, and survive a restart: another worker undoes the step that was in progress and does it again. A worker owns a run for a limited time that it keeps renewing, and it cannot write once another worker owns the run. Events pass through the event log, which the API reads, so the web app does not change.
- **Rate limits.** With `RATE_LIMIT_STORE=database`, which the Compose stack sets, the processes that serve the API count requests together in the table `rate_limits`; by default each counts its own. The API takes the address of a client from `X-Forwarded-For` only when the request comes from a proxy named in `FORWARDED_ALLOW_IPS`.
- **Outbound only.** The host needs outbound HTTPS to the LLM providers. Only port 443 is open to the internet.
- **Secrets.** Provider API keys exist only in the environment of the `api` service and of the workers, which call the models.

### Local development

![Deployment: local development](diagrams/deployment-local.drawio.svg)

| Process | Responsibility | Started with | Notes |
|---|---|---|---|
| Web dev server | Serves the web app and forwards `/api` to the API dev server, which keeps the same-origin rule of production | `pnpm dev` in `frontend/` | Port 3000 |
| API dev server | Same as `api` in production, reloaded on code change | Uvicorn with reload | Port 8000. Not implemented yet |
| Docker Compose services | Database, object storage and tracing, same roles as in production | The Compose file in `infra/` | Not implemented yet |
| LLM provider APIs | Same as in production; a local model server can replace them | - | - |

In mock mode the web app answers API requests from mocked handlers in the browser. Neither the API dev server nor the Compose services are needed, which is the only way to run the web app today.

## 7. Database

The schema is written in DBML in [`database.dbml`](database.dbml). No migration exists yet.

It is the storage form of [Data shape](../DATA_SHAPE.md): 36 tables in 5 groups.

| Table group | Tables |
|---|---|
| [`identity_and_settings`](diagrams/database/identity-and-settings.svg) | `users`, `auth_identities`, `sessions`, `user_settings`, `model_settings`, `provider_credentials` |
| [`workspace`](diagrams/database/workspace.svg) | `projects`, `project_members`, `project_key_counters`, `source_documents`, `document_versions`, `document_chunks` |
| [`conversation_and_execution`](diagrams/database/conversation-and-execution.svg) | `threads`, `messages`, `message_artifacts`, `message_items`, `runs`, `run_steps`, `run_events`, `interrupts`, `interrupt_artifacts`, `human_decisions`, `directives`, `directive_items` |
| [`artifacts_and_trace`](diagrams/database/artifacts-and-trace.svg) | `artifacts`, `artifact_items`, `artifact_revisions`, `item_revisions`, `artifact_revision_inputs`, `item_revision_inputs`, `item_embeddings`, `trace_links` |
| [`supporting`](diagrams/database/supporting.svg) | `exports`, `export_artifacts`, `comments`, `activity_events`, `notifications`, `idempotency_keys` |

![Database overview](diagrams/database/overview.svg)

The overview lists the tables of each group, with one line from a group to each group that its tables reference; the number on a line counts those foreign keys, leaving out the origin columns. The diagram of each group, linked from the table above, shows the columns of its tables and the lines between them:

- `?` after a type marks a nullable column. A type in italics is an enum, and the values of the enums are listed in the Enums box.
- A dashed box is a table of another group. A table marked Later belongs to a later phase.
- A line runs from the row of a foreign key to the table it references. At the foreign key end, a crow's foot with a circle and `*` mean that any number of rows may point at one row; in a one-to-one reference it is a bar with a circle and `0..1`. At the referenced end, two bars and `1` mean that the foreign key is NOT NULL, and a bar with a circle and `0..1` that it is nullable.
- Each foreign key is drawn in the diagram of the group that holds it. The foreign keys of the origin columns (`created_*`, `updated_*`, `changed_*`, `deleted_*`) are written in the row without a line, because nearly every table has them.

### Artifact storage

Requirements engineering output has two levels, artifacts and the items inside them, each in its own generic table. The items and their links are a property graph: an item is a node with a kind and properties, a trace link is a typed edge.

| Table | Role | Columns |
|---|---|---|
| `artifacts` | Upper level: a work product | Project, kind, title, summary, version, review status, origin, and `content`, a JSON column with the fields of the artifact kind |
| `artifact_items` | Lower level, and node of the trace graph | Artifact, kind, key, parent item, position, version, review status, origin, and `content`, a JSON column with the fields of the item kind |
| `trace_links` | Edge of the trace graph | Source item, target item, link type, target version, the quoted words of the source and of the target |

Options considered for the artifact fields:

| Option | Advantage | Disadvantage | Fits when |
|---|---|---|---|
| Generic tables, fields in a JSON `content` column | A field change is a change of the content schema in code, with no table migration; one table per level for every cross-kind feature; a new kind needs no table | The database does not check field names, types or enum values; filtering and sorting by a content field need a JSON expression and an index on it | Fields change often, as they do while prompts and agents are tuned |
| One table per kind with typed columns | The database enforces types and enums; plain queries on any field | Every field change is a migration; 19 tables and about 70 columns to keep in step with the prompts | The fields are stable |
| Generic table plus typed columns for a few fields | Fast filters on the chosen fields | Two places define a field | A content field becomes a frequent filter |

Decision: generic tables, one per level. Trade-off: correctness of content and links is the job of the application, through the checks listed in [Data shape: integrity rules](../DATA_SHAPE.md#integrity-rules). The fields of each kind are still defined up front, as version 1 of the content schema of that kind.

### Workflow vocabulary

Names that belong to one version of the workflow (agent roles, stages, node names, checkpoint options, directive kinds and item roles, artifact kinds, item kinds, link types, export templates) change from one experiment to the next. The question is where the list of allowed values lives.

| Option | Advantage | Disadvantage | Fits when |
|---|---|---|---|
| Database enum types | The database rejects an unknown value | Every new value is a migration; a value cannot be removed while old rows use it; the same list must also be kept in code | The list never changes |
| Lookup tables with foreign keys | The database rejects an unknown value; values are data, not migrations | The list still has to match the graph in code; values per workflow version need a version column on every lookup table | Values are managed by users at run time |
| Text checked against a versioned workflow definition in code | One list, next to the graph that uses it; a new experiment is a new definition version, with no migration; old runs stay readable with the version they ran with | The database does not check the values; the application must check every write | The values change with the code, which is this project |

Decision: text checked against the workflow definition. Every run stores `workflow_name` and `workflow_version`. The tables for human review and directives hold no name of a particular workflow: an interrupt stores the node that paused and the options it offered, a decision stores the key of the chosen option, and a directive stores its kind, its target node and its items with their roles. The checks are listed in [Data shape: integrity rules](../DATA_SHAPE.md#integrity-rules).

### Relational or graph database

The artifact model is a graph, so a graph database is a natural candidate. The decision depends on the rest of the data and on what the agent runtime can store its own state in.

| Requirement | Detail |
|---|---|
| Trace queries | From one item, follow links backward or forward up to about 6 levels; coverage and orphan lists per project |
| Size | Hundreds to a few thousand items per project |
| Other data in the same system | Users, sessions, projects, threads, runs, run events, interrupts: tabular, with transactions that span a run step and the items it wrote |
| Workflow checkpoints | Written by the agent runtime after every step, through a storage package of the runtime |

| Option | Advantage | Disadvantage | Fits when |
|---|---|---|---|
| PostgreSQL only, graph in `artifact_items` and `trace_links` | One database for application data, checkpoints, events and the graph; one transaction covers a step and the items it wrote; the runtime has a maintained PostgreSQL checkpoint package; traversal with a recursive query is enough at this size | Traversal queries are longer to write than in a graph query language; no built-in graph algorithms | The graph is small and traversals are shallow, which is this project |
| PostgreSQL with a graph extension | Graph query language over the same database | One more component to install and keep compatible; fewer hosting options | Traversal queries become many and complex |
| Graph database for artifacts and links, PostgreSQL for the rest | Native traversal, graph algorithms, graph visualisation tools | Two databases to run, back up and keep consistent; no single transaction across a step and its artifacts; checkpoints still need PostgreSQL | Cross-project knowledge graphs or deep traversals over large graphs |
| Graph database only | One database | The proposed architecture lists runtime checkpoint storage for SQLite and PostgreSQL, and long-term stores for PostgreSQL, MongoDB and Redis among others; none is a graph database. Checkpoint storage would have to be written and maintained by the team | Not recommended |

Decision: PostgreSQL only. The node and edge tables keep the model a graph, so moving them to a graph database later is a data copy, not a redesign: each row of `artifact_items` becomes a node, each row of `trace_links` an edge.

The agent runtime and a graph database are unrelated despite the name: the runtime's graph is the workflow of nodes and edges it executes, not a data store. A graph database can still be reached from inside a node as an ordinary tool or client.

### Other choices

- **Artifacts belong to a project.** `artifacts.project_id` is the scope, and `(project_id, key)` is unique on `artifact_items`. A thread does not own artifacts.
- **Keys come from a counter table.** `project_key_counters` holds the last number used per project and prefix, so a number is never reused.
- **Two levels, two tables.** An artifact (persona catalog, requirements analysis, requirement specification, product backlog, interview transcript, validation report, elicitation plan) is a row of `artifacts`. Each entry inside it is a row of `artifact_items` that points at the artifact through `artifact_id`. Items nest through `parent_item_id`, so sections can contain sections and items, ordered by `position` among siblings; the subtree of an item is read with a recursive query. Items are not copied into the artifact's `content`, and ordering needs no JSON expression. A revision of an artifact stores the versions of its items, which gives the state of the whole artifact at any earlier point.
- **Only items are traced.** Trace links connect items, so the graph has one node table. An artifact is reached from an item through `artifact_id`.
- **Lists of references from execution records are join tables**: to artifacts (`interrupt_artifacts`, `message_artifacts`, `export_artifacts`) to items (`message_items`, `directive_items`), and from a version to the inputs of the user that caused it (`artifact_revision_inputs`, `item_revision_inputs`). A join table that holds items of different roles says so in a `role` column instead of one table per role.
- **Not in the schema:** the workflow checkpoint tables, which the agent runtime creates and owns, keyed by `threads.id`; the model catalog, which is server configuration; `item_counts`, which is derived.

## 8. Not covered here

| Topic | Where |
|---|---|
| Entities, fields and traceability | [Data shape](../DATA_SHAPE.md) |
| Exact content schema of each artifact kind and item kind | [Content schemas](../schemas/README.md) |
| Endpoints, event stream format, request flows | [API design](../API.md) |
| Run lifecycle, messages during a run, failures and restarts | [Runtime](runtime.md) |
| How the interviewees are built from documents, and how their evidence is checked | [Persona evidence](persona-evidence.md) |
| How the web app draws the workflow and the artifacts from backend data | [Web app](web-app.md) |
| Model and provider selection | [README: Model Configuration](../../README.md#model-configuration) |
| Reasons for each technology choice | [Planning: Key decisions](../PLANNING.md#3-key-decisions--rationale-to-become-adrs) |
| Request sequences of a run | [API design: main flows](../API.md#7-main-flows) and [Runtime](runtime.md) |

## 9. Open points

1. **Name of the specification checkpoint.** The proposed architecture shows a checkpoint after the requirement engineer, with OK and not OK branches, but labels it `checkpoint_analysis`, the same as the analysis checkpoint. A graph cannot have two nodes with one name, so it is drawn as `checkpoint_spec`.
2. **What follows the validator.** The proposed architecture stops after the validator. Both edges drawn from it are assumed: pass ends the run, and fail sends the specification back to the requirement engineer. The alternative for fail is to route by the category of the issue: to the interview, the analysis, the specification or the backlog.
3. **`rework_elicitation` as an LLM node or plain code.** It is drawn as a control node. If it calls a model, it needs an agent role and a model setting.
4. **Three edges that the diagram does not draw yet.** The intent router can send a request to `corpus_builder`, when documents are missing, or straight to `persona_generator`, when only the interviewees change; and `checkpoint_personas` goes on to `analyst` when a revision leaves nobody new to interview.
5. **Production hosting.** A single host is assumed. A managed database or managed object storage changes the deployment diagram but not the building blocks diagram.
6. **Tracing tool.** Langfuse is drawn. If LangSmith is chosen, the tracing node moves outside the host as an external service.
7. **Interviewing personas in parallel.** The workflow interviews one persona at a time. Parallel interviews shorten a run, but calls that start at the same moment cannot reuse each other's prompt cache; one call must finish its first response before the others start.
8. **Long waits at a checkpoint.** A provider's prompt cache expires after minutes of no use (up to one hour with a longer setting that costs more to write). A run resumed after a longer wait pays the full input price once. Whether to request the longer setting for the step before a checkpoint is not decided.
9. **After re-analyse.** On the slide for the analysis checkpoint, the analyst reached by reject + re-analyse also has an arrow toward an interviewer node. It is not drawn, because the other slides send the analyst only to `rework_elicitation` or to the analysis checkpoint.

## 10. Review checklist

- [ ] Every building block in section 3 appears as a node in both deployment diagrams
- [ ] Every arrow between backend modules matches the import rules enforced by the linter
- [ ] Every node of the workflow has an agent role or is marked as control or human review
- [ ] Every dashed element has an entry in the open points
- [ ] No diagram label contains a requirement id or a document path
