# Execution classes

The target class structure for the execution of runs, to refactor towards. The run and its
operations are built (rows 1 and 2 of section 4), and the execution of a run is split into its
classes over the database (rows 5 to 8). It was drawn against `main` at `8312356f9`; the
work on the worker pool is tracked in #143.

The figures show the classes, their members and which layer of which module holds them. The text
below adds only what the figures do not show.

## 1. Execution of a run

![Class diagram of the execution of a run](diagrams/execution-run-classes.drawio.svg)

- The walk of a run depends on the port `WorkflowWalker` (`start`, `resume`, `continue_after_stop`),
  which tells it, as events, when a node is about to run, the state kept after it and when a step
  asked the user. `GraphWalker` in `modules/execution/infrastructure/walk/` implements it with
  LangGraph; only the modules of that folder import `langgraph`. The graph is built by looping over
  the steps of the definition, so no code lists the steps a second time.
- `StepExecution` records the progress itself, so the graph runs with `invoke()`.
- A review point stops the graph with `interrupt()`. The saver that `CheckpointSaverFactory` opens
  keeps the control state, and the decision resumes the graph from there (decision A3 in section 6
  of [the target architecture](agent-harness/07-target-architecture.md), #131).
  `LangGraphCheckpointStore` reads and copies the kept states; `InMemoryCheckpointStore` and
  `FakeWorkflowWalker` in `tests/support` keep the same contracts without LangGraph.
- `DatabaseStateStore` and `MemoryStateStore` keep one contract (refuse a stale claim, save all or
  nothing), so one test suite runs against both.

## 2. One step, the agent roles and the model call

![Class diagram of a step, the agent roles and the model call](diagrams/execution-step-classes.drawio.svg)

- A role receives in its constructor only the interfaces its task needs, so `RunExecution` builds the
  roles for each run. For example, only the corpus builder receives `DocumentSearch`, and
  `StepContext` carries only the data of the current step.
- Application packages may import `langchain_core` types, never a provider package.
- `ProviderChatModels` picks a provider by the prefix of the model id, and picks the
  OpenAI-compatible one for a model with its own base URL.
- The Assistant module imports the Workflow module, because its role calls a model through
  `ModelClient`.

## 3. Kinds of entries

![Class diagram of the entries and their trace links](diagrams/execution-entry-kinds.drawio.svg)

Each class of the diagram stands for a kind of entry, not for a class of the program code, because all
kinds are stored in the same form.

## 4. Code on main to reuse

The number is the one shown in the figures. Paths are relative to `backend/src/khoailanggraph/`.

| n | Class | Reuse |
|---|---|---|
| 1 | Run | Built in `modules/runs/domain/run.py`: `RUN_TRANSITIONS`, `cancel` and `resume`. The execution makes the other status changes through the methods of the run, in `modules/execution/application/walk/walk_execution.py` (`finish`) and `run_recovery.py` (`fail_stopped_run`) |
| 2 | RunService | Built as one class for each group of operations in `modules/runs/application/`, each marked as a part of `RunService`: `RunAccess`, `RunCancellation`, `RunRetry` and `RunResumption`. Start and `follow_up` are still in `modules/runs/infrastructure/service.py` (`create_run`, `unfinished_run_of_thread`, `ensure_budget`), `modules/runs/application/run_config_resolution.py` (`RunConfigResolver`, `RunPolicy`) and `walk_execution._start_follow_up`; `restore.py` (`bring_back`) is in the execution |
| 3 | JobQueue | Built: `shared/jobs`, on a table of its own. `background.commit_and_start` writes the job of a run when `RUN_EXECUTION=worker` |
| 4 | Worker, RunJobHandler | Built: `shared/jobs/worker.py` and `modules/execution/infrastructure/walk/run_jobs.py`, which asks `run_recovery.job_has_work` and `give_up_job` whether a job has a walk to do. A lease that runs out takes the place of a sweeper; the next worker undoes a step that a lost worker left running and goes on from the latest checkpoint instead of failing the run |
| 5 | RunExecution | Built in two parts. `modules/execution/application/walk/walk_execution.py` (`WalkExecution`: `walk_from`, `fail_unexpected`, `finish`) walks the graph and ends the run; `modules/execution/infrastructure/walk/run_execution.py` (`execute`) opens the session and builds the walk. `RunWalk` (`application/run_walk.py`) holds the stores, the limits and the spending of one walk, over the ports of `application/ports.py` (`WalkTransaction`, `RunJournal`, `WalkTrace`, `StepResultStore`, `ChangeSetStore`, `RunRewind`) until `DatabaseStateStore` takes them. `StartingState` (`application/starting_state.py`) builds the state a walk begins with, the part of `RunService.answer` and `retry` that the execution still does |
| 6 | GraphWalker | Built in `modules/execution/infrastructure/walk/graph_walker.py` as the implementation of the port `WorkflowWalker` (`modules/execution/application/walk/workflow_walker.py`): it streams the graph that `WorkflowGraphs.walker_of` compiles from the blueprint of the workflow and version the run froze, in the thread of the run, and sets the recursion limit |
| 7 | StepExecution | Built in `modules/execution/application/walk/step_execution.py`: `begin`, `finish`, the checkpoint and the messages handed to the router, and the text, notes and usage of the calls of the step. Still to move: the error codes of `nodes.safe_node`; one change set for each step |
| 8 | Guards | Built in `modules/execution/application/walk/step_guards.py` before each step: `StepGuard`, `Verdict`, `CancelGuard`, `StepLimitGuard` (a message sent meanwhile turns the walk to the intent router at the `safe_point` node that the graph puts after each node); and in `call_guards.py` before each call of a model: `CallGuard`, `StepTimeGuard`, `RunCostGuard`, `MonthBudgetGuard` |
| 9 | DatabaseStateStore | `RunWalk.commit`, the step row of `StepExecution.begin` and `finish`, `RunJournal.emit` for `append_event` |
| 10 | WorkflowDefinition, registry | `modules/workflow/requirements_graph/definition/workflow_definition.py`, `modules/workflow/workflows.py` (`workflow_named`), `modules/workflow/definition/definition.schema.json` |
| 11 | Conditions, `next_step` | `routing/next_node.py` and `routing/conditions.py` (the choice of the edge from the definition), `orchestrator.interviews_complete` |
| 12 | Agent roles | `nodes/<role>.py`: each `*_node` function becomes the three methods of its `ModelRole` subclass, `make_checkpoint` becomes `ReviewRole`; `outputs.py`, `review.py`, `corpus_search.run_search_loop` |
| 13 | PromptLoader | `modules/workflow/prompts/prompt_registry.py` (`load_cached`, `assemble_prompt`), unchanged |
| 14 | MeteredModelClient | `call_hooks.RunCallHooks` with the call guards of row 8, `_load_budget`, the retry of `nodes/model_calls.invoke`, `features/runs/usage.py` |
| 15 | ModelFactory, providers, UsageHandler | `modules/model_access/infrastructure/factory.py` (`ModelFactory`, `ServedModel`), `modules/model_access/infrastructure/providers/` (`OpenAIModelProvider`, `AnthropicModelProvider`), `modules/model_access/infrastructure/usage_handler.py` (`UsageHandler`), `modules/model_access/domain/call_cost.py` (`cost_of`), `modules/model_access/domain/model_registry.py` |
| 16 | Adapters | EntryReader: `SqlEntryLookup`; ProgressSink: `RunJournal.emit`, `add_notes`, `flush_text`; AnswerConfidence: `decisions.py`, with one module per provider (`mock_decision_model.py`, `llm_decision_model.py`, `jev_decision_model.py`); DocumentSearch: built in `shared/search`, put together by `tools/document_search.make_document_search`; UploadReader: `documents.sync_latest_texts`; MessageReader: `_pending_messages`, `_message_history`; CommentReader: nothing yet |
| 17 | StepResult and its save | `modules/artifacts/domain/rules/content_rules.py` (`validate_content`) and `link_rules.py` (`check_link`, `check_quote`), `EntryRules`, `ChangeSet`, and `save_changes`, called once at the end of the step |
| 18 | AssistantRole | `modules/assistant/application/reply.py` (`decide`, over the port `ReplyContext`), `application/command_checks.py` (`kept_commands`, over the port `CommandTargets`), `infrastructure/tools/reads.py`. The run of a reply is kept by the execution: `modules/execution/application/replies/reply_recording.py` (`ReplyRunRecording`) over `reply_run_state.py` (`RunStateUnit`), and the message is sent by `message_sending.py` (`send_message`); the assistant keeps only its `HandedOnLog` |

## 5. Open points

- `RunState` holds only the step and the returns used. `main` also keeps the active persona and the
  interview turn in its state; either the interviewer derives them from the saved transcripts, or the
  state gains two fields.
- The `ModelRole` structure comes from reading the model calls of the nodes; it has not been tried.
  The split of `nodes.py` kept the functions: each role is a file of functions, and the classes of
  row 12 come with the `ModelRole` step.
