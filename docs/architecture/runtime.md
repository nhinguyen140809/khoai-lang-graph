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
- **Human review.** A checkpoint node creates an interrupt with its options and questions, linked to its step. The run stays `interrupted` until the user chooses an option and answers the questions, and continues along the edge of that option. Questions an agent adds at run time never join this interrupt: they go to an interrupt of their own that asks and nothing else, so a review stays a review and a questionnaire stays a questionnaire. A checkpoint that is not in `review_checkpoints` of the run does not pause: its interrupt is resolved at once with the default option and the default answers, recorded as a decision without a user, so an automatic run, such as an experiment, still shows what it assumed.
- **Steps, events and interrupts.** Every event of a step, and the interrupt of a checkpoint step, point at their step. The sequence of the events and the sequence of the steps are separate counters of the run.
- **Rework.** A node, or the user's choice at a checkpoint, issues a directive that sends the workflow back to an earlier node. Each such loop increases the iteration count.
- **Safe points.** After every node, once its checkpoint is saved, the workflow checks the thread for pending messages, see [section 5](#5-messages-during-a-run).
- **Limits.** Before every LLM call the backend checks the cost limit of the run and the monthly budget of the user, and after it records the usage, in one place of the model layer, see [README: usage and cost control](../../README.md#model-configuration). The number of steps, the number of rework loops, and the time a node or a tool may take are bounded as well.

## 5. Messages during a run

The chat box stays open while a run works, so the user can send a message before the previous one is fully handled, the same way one keeps typing to an assistant that is still answering. The workflow handles such a message, an incremental intent, with the intent router: a node that decides which part of the workflow the message belongs to.

What happens to a message sent while a run is unfinished:

1. The message is stored with delivery status `pending`. It is never rejected because the thread has an unfinished run.
2. At the next safe point, the workflow finds the pending messages of its thread, and the next node becomes the intent router instead of the node that would have come next.
3. The intent router reads the pending messages, the current artifacts and the position of the run, and chooses a target: the node that should handle the change, from the targets the workflow definition allows. In version 1 these are the planner, the interviewer, the analyst, the requirement engineer and the backlog manager. When a message needs no change of course, for example a remark, the target is the node that would have come next.
4. The router issues a directive of kind `intent`, with the target node, the intent restated as an instruction, and the items it concerns. The messages become `delivered`, and the event stream sends `message_delivered`.
5. The run continues at the target node, which reads the directive as it reads a rework directive. A step that works again reads what every message of the run asked, oldest first, with the latest rework instruction and what the user wrote at its latest review, so that a later instruction does not take the place of an earlier request. A message sent during the first run is routed like any other; only the message that opens the project is the idea and no instruction. The router never sends the run past the step of work that was about to run when the message came: that step still has what came before it to do, an earlier request among it, and the later step reads the message when the run reaches it. The nodes after the target run again, as in a rework round, so artifacts produced before the message are brought up to date as well.

Delivery status of a user message:

![Delivery status of a message](diagrams/runtime-message-delivery.drawio.svg)

- A run that is `interrupted` takes no message until the user answers the review; the message is routed at the safe point right after the checkpoint.
- Messages left pending by a run that succeeded start the next run together, in the order they were sent, and that run begins at the intent router, which reads all of them. A retry of an intent router step reads the messages that step was given, and a retry from an earlier step keeps the instructions of the messages delivered after it: it goes back in the documents, not in what the user asked.

![Message sent during a run](diagrams/runtime-message-routing.drawio.svg)

### Decisions hold in later runs

A later run starts from the documents of the project, and from what the user decided in the runs before it: what they wrote or picked at a checkpoint and what they typed in a message, one line each, oldest first, at most the newest 80 lines. The planner, the persona generator, the analyst, the requirement engineer and the backlog manager read these lines as part of their directive, marked as holding unless the user has said otherwise since, and the validator reads them among the decisions. They ask for no new change, and they are no ground to take anything out. A request that a run left unanswered is not asked again by itself: the end of that run listed it.

### Changes the user makes in a document

A user edits a document in place while a review waits. The run takes these changes as given: an agent that writes the document again does not write over what the user wrote or edited and does not bring back what they deleted, unless a request of theirs asks for it, and the interviews follow the interviewees as the user left them, see [data shape: what the user wrote stands](../DATA_SHAPE.md#two-levels-artifact-and-item).

### Requests of the user are answered

An instruction that reaches an agent can still be ignored, so every request of the user is accounted for. A request is what a message asked (as the intent router restated it), what the user wrote at a checkpoint, or an answer they gave to a question. Each belongs to the step that answers it:

| What the user said | Step that answers |
|---|---|
| A message | The step the router sent it to; for the interviewer, the analyst, who reads what the interviews gave |
| An answer to the questions about the plan | `planner` |
| An answer that changed what the agent assumed about the interviewees | `persona_generator` |
| What was written or answered at the review of the interviewees | `analyst` |
| An answer about the analysis, or what was said while accepting it | `requirement_engineer` |
| What was said when the analysis was sent back | `analyst` |
| An answer that changed what the agent assumed about the specification, or what was said when it was sent back | `requirement_engineer` |
| What was said while approving the specification | `backlog_manager` |

Answers that the run took by itself, and answers that left the assumptions of the agent as they were, are no requests. The step reads its unanswered requests by id and says for each that it applied it (naming the items it wrote, replaced or took out, or the frame of its document), that the document already meets it (naming the items that do), or why it declines. The requirement engineer may also pass a request that is only about the backlog on to the backlog manager. The server holds the answer to what the pass changed: an answer that does not hold, or none, leaves the request open. A chat message tells the user the outcome of each, an open one is given to the next pass of its step, and the validation that ends the run lists those still open. A rework that is held to the issues of a validation may also change what an applied request names.

What this does not check: that the change is the one the user meant, which the reader judges at the review. A step that a run does not come back to leaves its open requests to the list at the end of the run.

A request that sends the run back to the planner makes the plan and the research again in the documents of the project: the earlier sources and observations become `superseded`, and what the user put into the corpus stays.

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
| `provider_error` | The LLM provider failed, after the retries and the fallback models of the role |
| `step_limit_exceeded` | The run reached its maximum number of steps: `max_steps`, plus one interview of steps for every interviewee beyond `target_personas_num` that the user asked for at the review of the personas |
| `cost_limit_exceeded` | The next LLM call would exceed the cost limit of the run |
| `budget_exceeded` | The next LLM call would exceed the monthly budget of the user |
| `timeout` | A node or a tool took longer than its time limit |
| `item_conflict` | Item updates kept conflicting with another run, see [section 6](#6-runs-at-the-same-time) |
| `server_restarted` | The API process stopped while the run was in a step, see below |

The rework loop limit does not fail a run: when it is reached, the workflow stops looping and continues forward with the current artifacts. Both loops are bounded by `max_iterations`: the analyst sends the interviews back for open conflicts at most that many times, then the conflicts go to the review of the analysis with a note; the validator sends the specification back at most that many times, then the run ends `succeeded` with a note that the documents are delivered with the issues of the last report still open. Every loop also keeps the steps that the rest of the run needs within `max_steps`: an interview ends early when the other personas, the analysis and one round of the specification would not fit otherwise, the analyst does not send the interviews back when a round would not fit, and the validator ends the run with its verdict when another round would not fit, so a long run ends with a verdict instead of failing with `step_limit_exceeded`. The rework after a failed validation is told the issues of high and medium severity, each with the items it flags, the words it accuses and the fix the validator suggested; the remarks of low severity are counted, so that the round fixes what blocks the build instead of rewriting the document around every remark. Each validation pass judges the same checklist and settles every open issue of the pass before it, see [Workflow: version 3](../workflow/README.md#3a-version-3).

Output of an agent that breaks an integrity rule in a part that can be left out does not fail the step either: a link to a key that no item has, a quote that is not the words of the item it quotes, a document that no search returned, and an evidence quote that a persona retyped are dropped or replaced by the stored words, and the step writes a note that says what was left out. A step that fails for another reason takes back what it wrote before it stopped, as a retry of that step would, so no half document stays in the project.

A reply that runs into a loop is stopped while it streams: when its last 4,000 characters hold no more than four different ones, the call ends with an error and is made again, up to the same number of attempts as a reply that cannot be parsed. Without this the call runs to the output token limit, which on a real run took nine minutes twice and used up the time limit of the step. The tokens of a call stopped this way are not reported by the provider, so the usage of the run does not count them.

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

Runs execute as tasks inside the API process, see [the deployment constraints](README.md#production). A stop, a crash or a deploy ends the tasks of the runs in progress. Everything already stored remains: the run rows, the event log, the items already written, the pending messages, and the workflow checkpoint saved after every completed step.

What the API does when it starts again:

![When the API starts again](diagrams/runtime-restart.drawio.svg)

For a run that was `running`, the step in progress is lost, including the cost of its partial LLM call; completed steps are not run, or paid, again on retry. Nothing is lost for a run that was `queued` or `interrupted`.

A planned deploy first stops starting new runs and waits, up to a configured time limit, for the steps in progress to finish; only steps still running after the limit are lost as above. The event stream of an open page drops with the process, and the browser reconnects by itself and replays what it missed from the event log.

The backend does not resume a `running` run by itself after a restart. The step in progress may already have written items, and running it again would write them twice. Automatic resume becomes possible once every step writes its items in a way that can be repeated safely (keyed by run and step), which is also what moving runs to separate workers requires.

## 8. Open points

1. **Targets of the intent router.** The five targets listed in [section 5](#5-messages-during-a-run) are assumed here.
2. **A chat message that answers the pending review.** While a run is `interrupted`, the user may type an answer to the review in the chat box instead of choosing an option. This design keeps such a message pending until the review is answered; reading it as the answer would need the router to run before the checkpoint continues.
3. **Retries after an item conflict.** Two more attempts is an assumption.
4. **Reaching the rework loop limit.** This design continues forward with the current artifacts. The alternative is to fail the run, which stops the user from getting any specification at all.
5. **Budgets in an LLM gateway.** The application enforces the monthly budget of each user itself. When the product opens to users outside the team, the check can move to an LLM gateway between the API and the providers, which would also hold the provider keys and per-user rate limits. The rules of [README: usage and cost control](../../README.md#model-configuration) keep that move inside the model layer and the deployment.
6. **A first message that is not clear enough.** Every first message starts a run today. The chosen direction, not designed yet: the planner goes to a checkpoint node `clarify_intent` without options when the intent is unclear, the user answers in the chat box, the answer resumes the run and the planner runs again. The message still starts the first run, so `initial_message_id` does not change, and the intent of the project is that message with its clarifying answers. A chat message that answers a question without options is then taken as the answer, which settles open point 2 for that case.

## 8a. Limits this build accepts

These are known and deliberate, not defects to discover:

- **A cycle is looked for inside one link type.** `derived_from`, `depends_on` and `supersedes` are each checked on their own, so a loop that mixes two of them passes. A mixed loop cannot be walked by the views, which follow one link type at a time, so it harms nothing today.
- **A retry puts the documents back, not the conversation.** `bring_back` restores artifacts and items and drops the links a replayed step wrote. Messages, directives, interrupts and the usage already spent stay as they were: the cost of a step is never refunded.
- **The rate limit lives in the process.** The windows of `api/rate_limit.py` are held in memory, so a deployment with several API workers multiplies the configured limit by the number of workers. One process is the deployment this document assumes.

## 9. Review checklist

- [ ] Every status transition has a trigger
- [ ] Every request that acts on a run has a defined result in every status
- [ ] A message is never lost silently: it starts a run, is delivered, or is shown as undelivered
- [ ] After a restart every run ends up in a defined status
- [ ] Every error code has a cause
