# Runtime

How a run behaves while it executes: how it starts, which statuses it passes through, what happens inside it, what happens to messages the user sends meanwhile, and what happens when something fails or the process stops.

The entities named here (Run, RunStep, Interrupt, HumanDecision, Directive, Message) and their fields are defined in [Data shape](../DATA_SHAPE.md). The endpoints, request bodies and events are defined in [API design](../API.md).

## Contents

- [Runtime](#runtime)
  - [Contents](#contents)
  - [1. What a run is](#1-what-a-run-is)
  - [2. Starting a run](#2-starting-a-run)
  - [3. Lifecycle](#3-lifecycle)
  - [4. Inside a run](#4-inside-a-run)
  - [5. Messages during a run](#5-messages-during-a-run)
  - [6. Runs at the same time](#6-runs-at-the-same-time)
  - [7. Failures, cancellation and restarts](#7-failures-cancellation-and-restarts)
    - [Failures](#failures)
    - [Cancellation](#cancellation)
    - [Retry](#retry)
    - [When the API process stops or restarts](#when-the-api-process-stops-or-restarts)
  - [8. Open points](#8-open-points)
  - [9. Review checklist](#9-review-checklist)

---

## 1. What a run is

A run is one execution of the agent workflow in a thread, from the moment it is created until it finishes.

- **A run is a stored resource with a status,** not an HTTP request. Closing the browser does not stop it.
- **One run can span several executions of the workflow runtime.** When a checkpoint pauses the workflow, the runtime's execution ends; when the user answers, the runtime continues on the same thread. Both belong to the same run.
- **A retry is a new run.** Running again from an earlier step creates a run that points at the original one through `retry_of_run_id`.
- **The evaluation harness does not create runs.** It calls the workflow as a library, without the API.

## 2. Starting a run

Work starts from the chat box. Creating a thread does not start anything; the first message does.

| Request | Effect |
|---|---|
| `POST /projects/{project_id}/threads` | Creates an empty thread |
| `POST /threads/{thread_id}/messages`, no unfinished run in the thread | Stores the message and starts a run with it as input |
| `POST /threads/{thread_id}/messages`, a run is unfinished | Stores the message; the run takes it in, see [section 5](#5-messages-during-a-run) |
| `POST /runs/{run_id}/retry` | Starts a new run from a step of a finished run |

The request and the response of the first message are shown in [API design: threads and messages](../API.md#threads-and-messages). The response comes back at once with the run in status `queued`; the run executes in the background, and the web app follows it through the event stream of the run.

Where a run begins in the workflow:

![Where a run begins](diagrams/runtime-run-entry.drawio.svg)

The message of the first run is the initial intent of the project: when a run starts while `initial_message_id` of the project is null, the backend sets it to the message in the same transaction, with a conditional update so that only one run can set it. Every run, the first one included, begins at the intent router, which decides which node should handle the message, see [section 5](#5-messages-during-a-run); a project that holds nothing yet always lands on the planner, because no later step has anything to read. The workflow state of every run carries the content of that first message as `initial_intent`, so the planner can read it when the router sends a later run back to it. A project created without a name is named by its first run, from that message; the event stream of the run sends `project_named`, see [API design: event types](../API.md#event-types).

## 3. Lifecycle

A run is unfinished while it is `queued`, `running` or `interrupted`, and finished once it is `succeeded`, `failed` or `cancelled`. A thread has at most one unfinished run.

![Run lifecycle](diagrams/runtime-run-lifecycle.drawio.svg)

The failures that end a run as `failed` are listed in [section 7](#7-failures-cancellation-and-restarts). An `interrupted` run waits for the user with no time limit. A finished run never changes status again.

## 4. Inside a run

What happens around every node of a run:

![Around every node of a run](diagrams/runtime-node-steps.drawio.svg)

- **Steps.** Nodes execute one after another. Each execution of a node is a run step, with the model it used, its tokens and its cost.
- **Events.** Every step appends events to the event log of the run: node start and end, generated text, tool calls, artifact changes, interrupts, delivered messages, errors, and the end. The event stream sends them to every open page, and a page that reconnects gets what it missed.
- **Artifacts.** Steps create and change items; every change adds a version.
- **Human review.** A checkpoint node creates an interrupt with its options and questions, linked to its step, and pauses the workflow inside the step: the step is `waiting` and the run `interrupted` until the user chooses an option and answers the questions. The answer resumes the same step from the saved checkpoint; the step applies the decision and the run continues along the edge of that option. Cancelling the run ends a `waiting` step as `failed`. Questions an agent adds at run time never join this interrupt: they go to an interrupt of their own that asks and nothing else, so a review stays a review and a questionnaire stays a questionnaire. A checkpoint that is not in `review_checkpoints` of the run does not pause: its interrupt is resolved at once with the default option and the default answers, recorded as a decision without a user, so an automatic run, such as an experiment, still shows what it assumed.
- **Steps, events and interrupts.** Every event of a step, and the interrupt of a checkpoint step, point at their step. The sequence of the events and the sequence of the steps are separate counters of the run.
- **Rework.** A node, or the user's choice at a checkpoint, issues a directive that sends the workflow back to an earlier node. Each such loop increases the iteration count.
- **Safe points.** After every node, once its checkpoint is saved, the workflow checks the thread for pending messages, see [section 5](#5-messages-during-a-run).
- **Limits.** Before every LLM call the backend checks the cost limit of the run and the monthly budget of the user, and after it records the usage, in one place of the model layer, see [README: usage and cost control](../../README.md#model-configuration). The number of steps, the number of rework loops, and the time a node or a tool may take are bounded as well.

## 5. Messages during a run

The chat box stays open while a run works, so the user can send a message before the previous one is fully handled, the same way one keeps typing to an assistant that is still answering. The workflow handles such a message, an incremental intent, with the intent router: a node that decides which part of the workflow the message belongs to.

What happens to a message sent while a run is unfinished:

1. The message is stored with delivery status `pending`. It is never rejected because the thread has an unfinished run.
2. At the next safe point, the workflow finds the pending messages of its thread, and the next node becomes the intent router instead of the node that would have come next.
3. The intent router reads the pending messages, the current artifacts and the position of the run, and chooses a target: the node that should handle the change, from the targets the workflow definition allows. In version 1 these are the planner, the interviewer, the analyst, the requirement engineer and the backlog manager; version 2 adds the corpus builder and the persona generator. The router chooses the latest step that can satisfy the whole request: the persona generator when the documents already speak for the people concerned, the corpus builder when documents are missing, and the planner when the idea or the kinds of stakeholders change. A step that runs again builds on what exists: the corpus builder adds only documents that the project does not have, and only those are read for findings. When the project does not hold what the target reads, the nearest step before it that can make it acts instead. When a message needs no change of course, for example a remark, the target is the node that would have come next.
4. The router issues a directive of kind `intent`, with the target node, the intent restated as an instruction, and the items it concerns. The messages become `delivered`, and the event stream sends `message_delivered`.
5. The run continues at the target node, which reads the directive as it reads a rework directive. The nodes after the target run again, as in a rework round, so artifacts produced before the message are brought up to date as well.

Delivery status of a user message:

![Delivery status of a message](diagrams/runtime-message-delivery.drawio.svg)

- A run that is `interrupted` takes no message until the user answers the review; the message is routed at the safe point right after the checkpoint.
- Messages left pending by a run that succeeded start the next run together, in the order they were sent, and that run begins at the intent router.

![Message sent during a run](diagrams/runtime-message-routing.drawio.svg)

Bounds:

- Every jump the router makes counts as a rework loop, so it is bounded by the maximum number of loops of the run.
- The router never targets the persona agent; to ask a persona again, it targets the interviewer.
- Routing costs one LLM call per safe point that finds pending messages; messages that arrive together are routed together.

## 6. Runs at the same time

- **One unfinished run per thread**. A message sent meanwhile goes into that run, see [section 5](#5-messages-during-a-run). A retry requested meanwhile answers `409 run_already_active`.
- **Runs of different threads may execute at the same time,** also in the same project. Because artifacts belong to the project, two such runs may change the same item.
- **Conflicting item updates.** Every item update by a step checks the version the step read, the same way an edit by the user does. When another run changed the item in between, the step runs again with the current items, up to two more times; after that the run fails with error code `item_conflict`.
- **Visibility.** The web app shows on a thread when another thread of the same project has an unfinished run.

![Item conflict between two runs](diagrams/runtime-item-conflict.drawio.svg)

## 7. Failures, cancellation and restarts

### Failures

A run becomes `failed` when one of these happens. The error code is stored on the run and sent in the `error` event.

| Error code | Cause |
|---|---|
| `node_failed` | A node raised an error that is not one of the codes below |
| `provider_error` | The LLM provider gave no answer: it failed after the retries, or it refuses the key or the model |
| `output_invalid` | The answer of the model could not be used, after it was asked to correct it |
| `refused` | The model refused to answer |
| `context_overflow` | What the model has to read is longer than it can take |
| `step_limit_exceeded` | The run reached its maximum number of steps |
| `cost_limit_exceeded` | The next LLM call would exceed the cost limit of the run |
| `budget_exceeded` | The next LLM call would exceed the monthly budget of the user |
| `timeout` | A node or a tool took longer than its time limit |
| `item_conflict` | Item updates kept conflicting with another run, see [section 6](#6-runs-at-the-same-time) |
| `server_restarted` | The process that executed the run stopped while the run was in a step, see below |
| `assistant_failed` | A turn of the assistant failed |

The rework loop limit does not fail a run: when it is reached, the workflow stops looping and continues forward with the current artifacts.

### Cancellation

The user cancels with `POST /runs/{run_id}/cancel`. The open call to the LLM provider is closed, the run becomes `cancelled`, and the event stream sends `done`. Items already written stay; tokens already generated are paid.

### Retry

`POST /runs/{run_id}/retry` with a step starts a new run from the workflow checkpoint saved before that step. The steps before it are not run again, so their LLM calls are not paid twice. The state saved after each step can be read with `GET /runs/{run_id}/steps/{step_id}/state`, which helps choose the step to retry from. The new run resolves its RunConfig when it starts, as any run does, so the settings saved since the run it retries apply: a run that failed at its cost limit can be retried after the limit is raised.

The steps after the chosen one changed the artifacts that the saved state does not know about, so before the new run starts, in one transaction, the backend brings the project back to that point:

1. Every artifact and item that the saved state references is set back to the referenced version, as a new version with change reason `restored`, when its current version differs.
2. Every item that a later step of the original run created is deleted, as a new version with change reason `deleted`.
3. Every trace link that a later step created is removed, and every link that a later step removed is created again.

Nothing is lost: every version stays in the revisions, so the original run can still be shown step by step. A retry answers `409 run_already_active` while any run of the project is unfinished, since that run could be changing the same artifacts.

### When the API process stops or restarts

This section is about `RUN_EXECUTION=background`, the default: runs execute as tasks inside the API process that took their request, see [the deployment constraints](README.md#production). With separate workers, [the next section](#when-a-worker-stops) applies instead. The process writes the job of each run, and of each reply of the assistant, in the table `jobs`, owned by itself from the start, and keeps renewing its claim while it does the job, as a worker does; so several API processes may share one database. A stop, a crash or a deploy ends the tasks of the runs in progress. Everything already stored remains: the run rows, the event log, the items already written, the pending messages, and the workflow checkpoint saved after every completed step.

The workflow keeps the state of a run after each step next to the database of the application: in tables of its own in Postgres, in a file beside a SQLite database (`<name>.checkpoints.db`), and in memory for an in-memory database. The setting `CHECKPOINT_BACKEND` overrides that choice.

What the API does when it starts again:

![When the API starts again](diagrams/runtime-restart.drawio.svg)

A step saves its writes only when it succeeds, so a step that stops leaves none of them in the documents.

For a run that was `running`, the step in progress is lost, including the cost of its partial LLM call; completed steps are not run, or paid, again on retry. Nothing is lost for a run that was `queued` or `interrupted`.

A planned deploy first stops starting new runs and waits, up to a configured time limit, for the steps in progress to finish; only steps still running after the limit are lost as above. The event stream of an open page drops with the process, and the browser reconnects by itself and replays what it missed from the event log.

A run whose process stopped keeps its job until the claim of that process runs out. Then an API process in `background` mode takes the job over and goes on with the run as [a worker does](#when-a-worker-stops); the picture above applies only to the runs that have no job, such as those of an older version: on startup a `running` one fails with `server_restarted`, which the user retries, and a `queued` one starts.

### When a worker stops

With `RUN_EXECUTION=worker`, which the Compose stack sets, the runs execute in worker processes, and a restart of the API ends no run. A run goes on by itself after its worker stopped:

1. **Planned stop.** The worker takes no new job, waits up to a configured time limit for the jobs in progress, and gives the others back to the queue.
2. **Sudden stop.** The worker no longer renews its claim on the run. The claim runs out, and another worker takes the run over.
3. **Going on.** The worker that takes over goes on in the thread of the run, from the state that the workflow kept after the last step that ended. A step is saved before that state is kept, so a step that ended is not run again even when its worker stopped between the two: the next worker takes back what the step returned. The step in progress, which had saved none of its writes, is closed and runs again. So nothing is written twice.

The calls to the model that the lost step had made are made again, and the cost of the run counts both. A worker that was only paused cannot write once another one owns the run. A run whose workers stopped a configured number of times fails with `server_restarted`.

## 8. Open points

1. **Targets of the intent router.** The targets listed in [section 5](#5-messages-during-a-run) are assumed here.
2. **A chat message that answers the pending review.** While a run is `interrupted`, the user may type an answer to the review in the chat box instead of choosing an option. This design keeps such a message pending until the review is answered; reading it as the answer would need the router to run before the checkpoint continues.
3. **Retries after an item conflict.** Two more attempts is an assumption.
4. **Reaching the rework loop limit.** This design continues forward with the current artifacts. The alternative is to fail the run, which stops the user from getting any specification at all.
5. **Budgets in an LLM gateway.** The application enforces the monthly budget of each user itself. When the product opens to users outside the team, the check can move to an LLM gateway between the API and the providers, which would also hold the provider keys and per-user rate limits. The rules of [README: usage and cost control](../../README.md#model-configuration) keep that move inside the model layer and the deployment.
6. **A first message that is not clear enough.** Every first message starts a run today. The chosen direction, not designed yet: the planner goes to a checkpoint node `clarify_intent` without options when the intent is unclear, the user answers in the chat box, the answer resumes the run and the planner runs again. The message still starts the first run, so `initial_message_id` does not change, and the intent of the project is that message with its clarifying answers. A chat message that answers a question without options is then taken as the answer, which settles open point 2 for that case.

## 8a. Limits this build accepts

These are known and deliberate, not defects to discover:

- **A cycle is looked for inside one link type.** `derived_from`, `depends_on` and `supersedes` are each checked on their own, so a loop that mixes two of them passes. A mixed loop cannot be walked by the views, which follow one link type at a time, so it harms nothing today.
- **A retry puts the documents back, not the conversation.** `bring_back` restores artifacts and items and drops the links a replayed step wrote. Messages, directives, interrupts and the usage already spent stay as they were: the cost of a step is never refunded.
- **By default the rate limit lives in the process.** Each API process counts in its own memory, so several of them multiply the configured limit by their number. With `RATE_LIMIT_STORE=database`, which the Compose stack sets, they count together.

## 9. Review checklist

- [ ] Every status transition has a trigger
- [ ] Every request that acts on a run has a defined result in every status
- [ ] A message is never lost silently: it starts a run, is delivered, or is shown as undelivered
- [ ] After a restart every run ends up in a defined status
- [ ] Every error code has a cause
