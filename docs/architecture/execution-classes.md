# Execution classes

The target class structure for the execution of runs, to refactor towards. None of it is implemented
yet. It was drawn against `main` at `8312356f9`; the work on the worker pool is tracked in #143.

The figures show the classes, their members and which layer of which module holds them. The text
below adds only what the figures do not show.

## 1. Execution of a run

![Class diagram of the execution of a run](diagrams/execution-run-classes.drawio.svg)

- Only `GraphWalker` imports `langgraph`. It builds the graph by looping over the steps of the
  definition, so no code lists the steps a second time. The router returns `state.step` or `END`, so
  the library never decides the order.
- `StepExecution` records the progress itself, so the graph runs with `invoke()`.
- A review point ends the walk. The answer sets the next step in the saved state and queues the run
  again, and the next walk starts there. This is why no checkpointer and no `interrupt()` are used
  (#131).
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
| 1 | Run | Status changes now spread over `features/runs/executor.py` (`_finish`, `recover_runs`) and `features/runs/service.py` |
| 2 | RunService | `features/runs/service.py` (`create_run`, `next_run_number`, `unfinished_run_of_thread`, `ensure_budget`), `resume.py` (`option_problems`, `answer_problems`), `restore.py` (`bring_back`), `config.py` (`resolve_run_config`); `follow_up` from `executor._start_follow_up` |
| 3 | JobQueue | Built: `platform/jobs`, on a table of its own. `background.commit_and_start` writes the job of a run when `RUN_EXECUTION=worker` |
| 4 | Worker, RunJobHandler | Built: `platform/jobs/worker.py` and `features/runs/jobs.py`. A lease that runs out takes the place of a sweeper; `recovery.undo_lost_step` lets the next worker go on instead of failing the run |
| 5 | RunExecution | `RunWalker.execute`, `_entry`, `_fail_unexpected`, `_finish` |
| 6 | GraphWalker | `modules/workflow/requirements_engineering/graph.py` (`build_re_graph`), `routing.route_start` for the start edge, the `recursion_limit` of `_graph_config` |
| 7 | StepExecution | `executor.py`: `_begin_step`, `_on_step_done`, `_record_checkpoint`, `_hand_messages_to_router`; error codes of `nodes.safe_node` |
| 8 | Guards | `executor.py`: `_cancelled`, the step limit and the pending messages in `_on_task_start`, `_pending_messages` |
| 9 | DatabaseStateStore | `RunWalker.commit`, the step row of `_begin_step` and `_on_step_done`, `RunJournal.emit` for `append_event` |
| 10 | WorkflowDefinition, registry | `modules/workflow/requirements_engineering/definition.py`, `modules/workflow/workflows.py` (`workflow_named`), `modules/workflow/shared/definition.schema.json` |
| 11 | Conditions, `next_step` | `routing.py` (the route functions, `next_after_checkpoint`), `orchestrator.interviews_complete` |
| 12 | Agent roles | `nodes.py`: each `*_node` function becomes the three methods of its `ModelRole` subclass, `make_checkpoint` becomes `ReviewRole`; `outputs.py`, `review.py`, `corpus_search.run_search_loop` |
| 13 | PromptLoader | `modules/workflow/prompts.py` (`load_cached`, `assemble_prompt`), unchanged |
| 14 | MeteredModelClient | `executor.UsageGate`, `_load_budget`, the retry of `nodes._invoke`, `nodes._chat_turn`, `features/runs/usage.py` |
| 15 | ModelFactory, providers, UsageHandler | `modules/model_access/factory.py` (`ModelFactory`, `ServedModel`), `modules/model_access/providers/` (`OpenAIModelProvider`, `AnthropicModelProvider`), `modules/model_access/usage.py` (`UsageHandler`, `cost_of`, `add_usage`), `modules/model_access/registry.py` |
| 16 | Adapters | EntryReader: `SqlEntryLookup`; ProgressSink: `RunJournal.emit`, `add_notes`, `flush_text`; AnswerConfidence: `decisions.py`; DocumentSearch: built in `shared/search`, put together by `tools/document_search.make_document_search`; UploadReader: `documents.sync_latest_texts`; MessageReader: `_pending_messages`, `_message_history`; CommentReader: nothing yet |
| 17 | StepResult and its save | `domain/rules.py` (`validate_content`, `check_link`, `check_quote`), `EntryRules`, `ChangeSet`, and `save_changes`, called once at the end of the step |
| 18 | AssistantRole | `features/assistant/service.decide`, `recorder.py`, `tools/reads.py` |

## 5. Open points

- `RunState` holds only the step and the returns used. `main` also keeps the active persona and the
  interview turn in its state; either the interviewer derives them from the saved transcripts, or the
  state gains two fields.
- The `ModelRole` structure comes from reading the model calls in `nodes.py`; it has not been tried.
- Pull requests #122 and #123 change the workflow definition and `nodes.py`; check rows 10 to 12 again
  after they merge.
