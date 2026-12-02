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
- **Human review.** A checkpoint node creates an interrupt with its options and questions, linked to its step. The run stays `interrupted` until the user chooses an option and answers the questions, and continues along the edge of that option. Questions an agent adds at run time never join this interrupt: they go to an interrupt of their own that asks and nothing else, so a review stays a review and a questionnaire stays a questionnaire. A checkpoint that does not pause in the run (the questions of the agents pause when the reviews they precede are on, see [data shape: RunConfig](../DATA_SHAPE.md)) does not wait: its interrupt is resolved at once with the default option and the default answers, recorded as a decision without a user, so an automatic run, such as an experiment, still shows what it assumed.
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
5. The run continues at the target node, which reads the directive as it reads a rework directive. A step that works again reads what the messages of the run asked of it, oldest first, with the latest rework instruction when it is for that step and what the user wrote at its latest review (the interviewer and the analyst read what was sent to either), so that a later instruction does not take the place of an earlier request. A message sent during the first run is routed like any other; only the message that opens the project is the idea and no instruction. The router never sends the run past the step of work that was about to run when the message came: that step still has what came before it to do, an earlier request among it, and the later step reads the message when the run reaches it. The nodes after the target run again, as in a rework round, so artifacts produced before the message are brought up to date as well.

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
| An answer that changed what the agent assumed about the analysis | `analyst`, which writes it in before the review; a point left to the interviewees is asked of them instead |
| What was said while accepting the analysis | `requirement_engineer` |
| What was said when the analysis was sent back | `analyst` |
| An answer that changed what the agent assumed about the specification, or what was said when it was sent back | `requirement_engineer` |
| What was said while approving the specification | `backlog_manager` |

Answers that the run took by itself, and answers that left the assumptions of the agent as they were, are no requests. The step reads its unanswered requests by id and says for each that it applied it (naming the items it wrote, replaced or took out, or the frame of its document), that the document already meets it (naming the items that do), or why it declines. The requirement engineer may also pass a request that is only about the backlog on to the backlog manager. The server holds the answer to what the pass changed: an answer that does not hold, or none, leaves the request open. For an answer to an open point, "already met" with a change to an item the point is about is the answer carried out, and "already met" with no change, while the last check still reports the point, settles nothing; a later check that no longer finds the point settles it. A chat message tells the user the outcome of each, an open one is given to the next pass of its step, and the validation that ends the run lists those still open. A repair held to the issues of a check may also change what an applied request names.

### Interviews held again

A round that comes back to interviews already held is there to ask. When the newest instruction to the interviewer names interviewees, only they are asked again (and any interviewee not interviewed yet). An interviewer that would end such an interview before its first question is told once to ask; a named interviewee is then asked the question it wrote, if it wrote one. A request sent to the interviewer is not settled as `applied` when no question was asked, nor as `applied` or `already_met` when a named interviewee was not asked: the chat says who was left out, and the request stays open. An interview that ends because the run is nearly out of steps is told so, so that it is not reported as the turn limit.

A point the user leaves to the interviewees holds one more round: only the people the point is between, or who want the requirements it is about, are asked, and everyone when it names nobody. When the round is held and the point is still open, it is the user's again: the analyst may ask about it, with the choice to leave it to the interviewees once more. A review sent back for new interviews, or a point left to the interviewees, is not settled as `applied` when no question was asked. The analysis that follows reads which messages are new since the one before: they are marked, and a note counts them.

### Interviewees stay

A later pass of the persona generator keeps every interviewee that stands. It replaces or takes out one only on words of the user that it quotes, and adds one when it quotes such words, or when a request waits and no standing interviewee is of that type; anything else it writes is not stored, and the step says so. After interviews have been held, only the new interviewees are asked. Interviewees the user wrote or edited stay as before.

### Order of questions, checks and reviews

A review always shows the document as the answers before it leave it, and a document the user approved is not written again without them.

1. The analyst asks, at `ask_analysis`, only questions that each settle an open point of the analysis: a question that names no such point, or one the user has settled, is not asked, and the step says so. Each question also offers to leave the point to the interviewees. An open point that no question is about is asked by the server, in words made from the point itself: its readings, or the resolutions proposed for it, are the choices, or the user writes the answer when there are fewer than two. Such a question has no default, since only the user may decide it, and a choice closes the point in code, whatever the agents write afterwards. A review carries at most three questions, conflicts first.
2. Answers go back to the analyst, which writes them in and asks nothing more: the questions of the analysis are one round. A point that pass raised, or one beyond the three, is listed at the review of the analysis, where the user may answer it or leave it. A point left to the interviewees goes through `rework_elicitation` to a new round, whose analysis may ask again. A redo of the analysis asked for at the review is no new round and asks nothing.
3. The requirement engineer writes the specification, asks, and writes the answers in.
4. `spec_check` judges the specification alone. When a point blocks, that is, a fact the code holds, the engineer repairs it once, held to the issues found; then the review of the specification follows, and its first lines say what the check still holds open. The remarks are listed there and send nothing back by themselves.
5. After the approval the backlog is written and the validator judges both documents. What the backlog manager can fix (blocking issues of category `backlog` or `traceability`) goes back to it. What else the user has not answered is asked at `ask_open_issues`, see [what a check blocks](#what-a-check-blocks); what the user leaves stays open in the report: the run ends `succeeded`, and a last message lists the open points, remarks included also when the documents pass, most severe first, with the fix the validator suggests, and says how to have them changed.

### What a check blocks

The validator says what it finds and how severe it is. Only what the code holds as a fact holds up a run: a judgment of a model changes from one check to the next, so a run that waited for it did not end.

| Rule | Detail |
|---|---|
| What a model judges is a remark | A point of the validator blocks nothing, however severe it is called, a contradiction with a decision of the user included. The review lists it with its answers, and the user chooses whether to have it fixed |
| Facts of the code block | A finding of the checks of the code, a request that no step answered, that a step declined or that was passed to the backlog, and a check not made block wherever they lie |
| A doubt of the check | A request that a step says is done and the check says is not is a remark titled `Not done yet: …` |
| Asked once | A point the user answered is not asked again at any review. It stays in the report, the first lines of the review of the specification say how many of them still keep the documents from passing, and a message of the user asks for more |
| One full review, then verification | The first check reviews a document whole. A later check settles the open points and the requests of the user, and looks at what changed since the last check |
| Approval | Approving leaves the points of the review as the user saw them: the check after it does not ask them again while what they flag stays as it was |
| The last question | `ask_open_issues` asks when a point blocks that the user has said nothing about, and otherwise once in a run, for the remarks |
| Two repairs | After two repairs that left a point open, no repair takes it by itself: the user accepts it or asks for another |
| What settles a point | A point says what has to be true for it to be closed. Later checks judge that and cannot add to it |
| A value the user typed | When a choice asked for a number and every number typed is now written into an item the point flags, where it was not before, the code closes the point. A value named only in the reason of an item does not count |
| Closing by choice | A proposed answer that keeps the documents as they are closes the point |
| Verdict | A report passes when no open point blocks. Closing or accepting the last blocking point makes it pass |
| Full review again | After a big rework the user may ask for one at `ask_spec` |

A repair, whether a check sent it back or the user only chose points, writes the items the points flag and those its answer to a point names as changed with them, such as another requirement that uses the same term; after a check the engineer asks only what it cannot fix a point without knowing, and nothing about a point the user has already answered. A question about a new subject is not asked: the review of the specification names it before the words of the engineer, so that the user can ask for it.

### Open issues the user settles

A question of a review may name the ambiguity or conflict that its answer settles. Once answered, with a choice or by leaving the default, the server closes that issue with the question and the answer. A point the user decided, by an answer or in words a resolution quotes, stays decided: a later pass cannot open it again, also under a new key that replaces it, and only later words of the user, quoted, decide it anew. An open issue under another title that says it replaces a decided one is another question: both stand, and the new one is not answered with the old answer. One point is one standing item: an issue written again under the title of one that stands keeps its key, and of the copies an earlier pass left, the one written last replaces the others, so that no point is counted twice. An answer typed instead of a choice settles nothing by itself: the step that reads it decides. A resolution that says the user chose, decided or asked something is kept only when it quotes words the user said, which are then written beside it; otherwise the issue stays open and the step says so. What this does not check: that a requirement agrees with what the user decided. The agents are told that the user outranks the interviewees, and the validator is told to report a contradiction, which is a remark.

An item stands on what the user did when they wrote or edited it, when a pass wrote it to carry out their words, or when they confirmed it, as they do an assumption. A pass changes or replaces such an item only for a request of theirs that is about it, or for a point being fixed that flags it. Otherwise the change is not written, or, for an item of another name that was to replace it, the new item is written beside it, and a note of the step says so. An assumption is a question to the user, so one that would take the place of a decided assumption, or says it again, is not written at all. Where the user said at a review that an assumption is wrong, the one written again or in its place, directly or through others, stays unconfirmed but is not put to them as a question: the review of the analysis names it, so that they can ask for a change. The requirement engineer reads whether an assumption is confirmed or follows such a correction, and the validator reads both among what is settled. Since a question may be left unasked, the requirement engineer writes nowhere in a document that something is asked at a review. The agents that ask the user (persona generator, analyst, requirement engineer) read what the user answered to questions at every point of the run, not only at their own review.

An answer to an open point counts as applied only when the pass changed the point or an item it is about, or wrote a new item. The report of a step ends with the items it wrote and took out, counted by the code. What this does not check: that the change is the one the user meant, which the reader judges at the review. A step that a run does not come back to leaves its open requests to the list at the end of the run.

The corpus holds only documents that the curation kept from what the search returned or the user uploaded. A search that fails, such as one whose connection is closed, is skipped and said in the step log, and the agent searches on; a page that cannot be fetched keeps its snippet. The search agent is told which pages could not be read, as only a page that could is worth keeping. When the curation keeps none and the user uploaded nothing, the step searches once more, told why nothing was kept, and chooses from the pages it had not judged. When it still keeps none, the documents the user uploaded are read; without any, the research step fails and says what the search found, and running that step again searches anew.

A request that sends the run back to the planner makes the plan and the research again in the documents of the project: the earlier sources and observations become `superseded`, and what the user put into the corpus stays.

Bounds:

- Every jump the router makes counts as a rework loop, so it is bounded by the maximum number of loops of the run.
- The router never targets the persona agent; to ask a persona again, it targets the interviewer, and names the interviewees the message asks for.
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
| `step_limit_exceeded` | The run reached its limit of steps: `max_steps`, plus one interview of steps for every interviewee beyond `target_personas_num`, plus the steps of everything the user asked for beyond one pass (a document sent back, an answer that changes one, a new round of interviews, a message sent during the run). The step it stopped before is kept as a failed step, so the run can be retried from it |
| `cost_limit_exceeded` | The next LLM call would exceed the cost limit of the run |
| `budget_exceeded` | The next LLM call would exceed the monthly budget of the user |
| `timeout` | A node or a tool took longer than its time limit |
| `item_conflict` | Item updates kept conflicting with another run, see [section 6](#6-runs-at-the-same-time) |
| `server_restarted` | The API process stopped while the run was in a step, see below |

The rework loop limit does not fail a run: when it is reached, the workflow stops looping and continues forward with the current artifacts. Both loops are bounded by `max_iterations`: the analyst sends the interviews back for open conflicts at most that many times, then the conflicts go to the review of the analysis with a note; the validator sends the backlog back at most that many times, then the run ends `succeeded` with a note that the documents are delivered with the issues of the last report still open. The check of the specification repairs it at most once before each review, and a point is repaired at most twice before the user decides it. Every loop also keeps the steps that the rest of the run needs: an interview ends early when the other personas, the analysis and the specification would not fit otherwise, and the analyst, the check and the validator do not send work back when the round would not fit, so a long run ends with a verdict instead of failing with `step_limit_exceeded`. A repair is told the issues of high and medium severity, each with the items it flags, the words it accuses and the fix the validator suggested; the remarks of low severity follow them. Each validation pass judges the same checklist and settles every open issue of the pass before it, see [Workflow: version 3](../workflow/README.md#3a-version-3).

Output of an agent that breaks an integrity rule in a part that can be left out does not fail the step either: a link to a key that no item has, an item that says it replaces one of another kind, a link that would close a loop of dependencies, a quote that is not the words of the item it quotes, a document that no search returned, and an evidence quote that a persona retyped are dropped or replaced by the stored words, and the step writes a note that says what was left out. A step that fails for another reason takes back what it wrote before it stopped, as a retry of that step would, so no half document stays in the project.

A reply that runs into a loop is stopped while it streams: when its last 4,000 characters hold no more than four different ones, the call ends with an error and is made again, up to the same number of attempts as a reply that cannot be parsed. Without this the call runs to the output token limit, which on a real run took nine minutes twice and used up the time limit of the step. The tokens of a call stopped this way are not reported by the provider, so the usage of the run does not count them.

### Cancellation

The user cancels with `POST /runs/{run_id}/cancel`. The open call to the LLM provider is closed, the run becomes `cancelled`, and the event stream sends `done`. Items already written stay; tokens already generated are paid.

### Retry

`POST /runs/{run_id}/retry` with a step starts a new run from the workflow checkpoint saved before that step. The steps before it are not run again, so their LLM calls are not paid twice. The state saved after each step can be read with `GET /runs/{run_id}/steps/{step_id}/state`, which helps choose the step to retry from. The new run resolves its RunConfig when it starts, as any run does, so the settings saved since the run it retries apply: a run that failed at its cost limit can be retried after the limit is raised. When the step before it is a checkpoint the user decided, the decision is applied to that state again, so a retry does not lose their last answer.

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
