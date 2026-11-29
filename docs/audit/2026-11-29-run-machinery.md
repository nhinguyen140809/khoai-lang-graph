# Audit of the run machinery, 2026-11-29

Branch `fix/pipeline-quality`, from `41636b69`. Every row was checked against the code, a test or
the database `backend/data/investigate.db`, never against a docstring. Paths are relative to
`backend/src/khoailanggraph/` unless they start with `tests/`. Line numbers are those of the last
commit of the branch.

State: **VERIFIED** (evidence given), **BROKEN** (failing test first; fixed, or filed with a
severity), **OPEN** (not answered, with the reason). Class of a BROKEN row: blind check ·
impossible threshold · contract conflict · brittle guard · bookkeeping · missing test.

## Domain 1 — Checkpoints and interrupts

| id | state | evidence | class | fix commit |
|---|---|---|---|---|
| D1.1 | VERIFIED | `definition.v3.json`: 7 checkpoints. `ask` (no option): `ask_message`, `checkpoint_plan`, `ask_personas`, `ask_analysis`, `ask_spec`. `review`: `checkpoint_personas` (approve, other), `checkpoint_analysis` (accept, reject_reanalyse, reject_reinterview, other), `checkpoint_spec` (ok, not_ok, other). Routes: `agents/requirements_engineering/routing.py` `CHECKPOINT_ROUTES`; `tests/test_definition.py::test_checkpoint_options_route_and_default_exactly_once` | | |
| D1.2 | VERIFIED | `select node, count(*) from interrupts group by node` on investigate.db: checkpoint_spec 13, checkpoint_personas 13, checkpoint_plan 11, ask_personas 11, checkpoint_analysis 10, ask_analysis 9, ask_spec 7 (before the runs of this audit). `ask_message` never fired: no run received a message the router found unclear; the path exists (`nodes.py` intent router, `clarified` at :4127) | | |
| D1.3 | VERIFIED | `human_decisions.option`: never chosen in a real run: `reject_reanalyse`, `checkpoint_analysis/other`, `checkpoint_spec/other`. Offered by the API (options of the interrupt) and covered by fake runs: `tests/test_api_executor.py` (rejecting with feedback, "something else") | | |
| D1.4 | VERIFIED | Answers land: ask_analysis answers reach the engineer through `_decisions_of` (`nodes.py:157`); ask_spec answers return to the engineer (`routing.py` `route_after_ask_spec`); `tests/test_api_executor.py::test_the_answers_about_the_specification_are_written_into_it_before_the_review`. Real run Q3: the rework answers (calm by tempo and loudness, three skips) are in the requirements that closed VAL-003…008 | | |
| D1.5 | VERIFIED | An `ask` interrupt has `options: []`; the answer has no `option` (`features/runs/resume.py:19` refuses one). Plan answers join `initial_intent` (`_settle_asked_idea`); ask_message answers go to the router brief | | |
| D1.6 | BROKEN → fixed | A `review` checkpoint paused even when none of its documents existed. It now takes its default, recorded silent: `tests/test_run_machinery.py::test_a_review_of_a_document_that_does_not_exist_does_not_pause` | missing test | 5bb92842 |
| D1.7 | VERIFIED | `tests/test_run_machinery.py::test_a_run_never_waits_at_two_interrupts_at_once` | | 39807d55 |
| D1.8 | VERIFIED | `tests/test_run_machinery.py::test_a_waiting_run_outlives_a_restart_and_goes_on_from_its_answer`; `recover_runs` (`features/runs/executor.py:1119`) keeps `interrupted` | | 39807d55 |
| D1.9 | VERIFIED | `tests/test_run_machinery.py::test_the_same_answer_sent_twice_with_one_key_is_one_decision`: same key replays, another key gets 409 | | 39807d55 |
| D1.10 | VERIFIED | `tests/test_run_machinery.py::test_an_answer_to_a_settled_foreign_or_unoffered_interrupt_changes_nothing`: settled 409, foreign 404, unoffered option 422, run unchanged | | 39807d55 |
| D1.11 | VERIFIED | `tests/test_run_machinery.py::test_a_run_stopped_while_it_waits_cannot_be_answered_afterwards`: cancel → `cancelled`, resume → 409. Running and queued runs: `router.py:672` (finished run 409) | | 39807d55 |
| D1.12 | VERIFIED | `other` becomes a pending message of the same run, routed by `intent_router` (`executor.py:769` `_on_task_start` diverts to the router); one document, no second run; existing test of "something else" in `tests/test_api_executor.py` | | |
| D1.13 | VERIFIED (as designed) | A retry resolves `run_config` when it starts (`architecture/runtime.md` "Retry", `DATA_SHAPE.md` RunConfig), so a review the first run stopped at is taken by its default when the settings of now do not name it: `tests/test_run_machinery.py::test_a_retry_from_a_review_takes_the_settings_of_now_and_counts_no_outcome_twice`. This audit first marked it broken without reading the design; the change `97fe6762` was reverted (`bea7faf4`). Keeping the reviews would be a change of the design | — | — |

## Domain 2 — Loops, budgets, convergence

| id | state | evidence | class | fix commit |
|---|---|---|---|---|
| D2.1 | VERIFIED | router⇄ask_message: `clarified` (`nodes.py:4127`). planner⇄checkpoint_plan, persona_generator⇄ask_personas: `_ask_once`; requirement_engineer⇄ask_spec: `_ask_once_a_round` (`nodes.py:1360`), `tests/test_validation_rules.py::test_the_engineer_sent_back_by_the_validation_may_ask_a_new_question`, `tests/test_api_executor.py::…written_into_it_before_the_review` (asked once). interviewer⇄persona_agent: max_turns, `tests/test_workflow.py::test_an_interview_that_reaches_the_turn_limit_is_closed_and_summed_up_too`. analyst→interviews: `_may_rework` + max_iterations. validator→engineer: max_iterations + `_room_for_a_round` (`nodes.py:3535`), `tests/test_validation_rules.py::test_a_check_the_model_leaves_out_is_failed_and_the_report_does_not_pass` (a validator that always fails ends). corpus search: `tests/test_corpus_search.py::test_the_agent_gets_the_error_of_a_bad_call_and_the_loop_is_bounded`. Human loops (other, reject) are bounded by the user | | 2088fb2b |
| D2.2 | OPEN | Steps are reserved for a validation round (`_room_for_a_round`) and for the analysis after the interviews (`AFTER_INTERVIEW_STEPS`), but no test shows that an answer already given at `ask_spec` is applied when the step limit is reached on the walk back; the step limit is checked before each node (`executor.py:769`), so it could refuse the engineer step that applies the answer | | |
| D2.3 | VERIFIED | Per run: `run.step_count` against `_step_limit` (`executor.py:776`); a resume continues the same count; a retry is a new run with its own count, and starting one needs a user action | | |
| D2.4 | VERIFIED | `executor.py:228`: `RunLimitError("cost_limit_exceeded", "The run reached its cost limit of … US dollars.")`, raised before the call, not a provider error | | |
| D2.5 | VERIFIED | Messages name the budget: cost (`executor.py:228`), steps ("The run reached its limit of N steps.", `executor.py:779`), month budget (`budget_exceeded`); `tests/test_api_executor.py::test_the_step_limit_fails_the_run`, `::test_a_spent_budget_refuses_new_work` | | |
| D2.6 | BROKEN → fixed | The rework directive paraphrased the issues; now `validation_directive` (`nodes.py:185`) lists each open issue with key, category, severity, flagged items with their quotes and the fix | bookkeeping | f877725f |
| D2.7 | BROKEN → partly fixed | A rework rewrote requirements no issue named and brought new issues (Q5: rules on past choices and interests; Q6: 'podcasts' added to an unflagged requirement), and rewrote every item with the same words. Now a validation rework answers each issue by key (`_check_the_answers`) and a change to an unflagged requirement is not written (`_hold_to_the_flagged`); `tests/test_validation_rules.py::test_the_rework_of_a_failed_validation_writes_only_what_the_issues_flag`. Still no check that a round changed anything; bounded by max_iterations. Open issues per round: Q2 13→11, Q3 9→4, Q4 18→16, Q5 9→6, D1 10→3, Q6 4→4, Q7 4→1 | blind check, brittle guard | 6044c7e5, a2a451e1 |

## Domain 3 — Evidence assembly and prompts

| id | state | evidence | class | fix commit |
|---|---|---|---|---|
| D3.1 | VERIFIED (inputs) / OPEN (evidence) | A declared input that is not supplied raises (`agents/requirements_engineering/prompts.py:197`), and every role runs in the fake end-to-end tests (`tests/test_api_runs_e2e.py`). Whether the rendered text holds the evidence each rule needs is harnessed for the validator only; not extended to every role | missing test | — |
| D3.2 | VERIFIED | Truncation is in the conversational nodes only: transcript tail of 8 messages (`TRANSCRIPT_TAIL`), persona knowledge 4000 chars, page text 8000 (`tools/research.py`), curation preview 1200. The analyst, engineer, backlog manager and validator read every item untruncated, so no check's evidence is cut. The cuts are silent | | |
| D3.3 | BROKEN → fixed | `LatentNeedDraft.evidenced_by` had `min_length=1` while analyst v4 asked for a need of the idea with no message: unsatisfiable. No `pattern=` in `outputs.py` | impossible threshold | 68c11cf7 |
| D3.4 | VERIFIED | `tests/test_workflow.py::test_every_prompt_loads_and_validates` (`tests/test_workflow.py:290`) loads every `prompt_version` of the definition through the loader the code uses | | |
| D3.5 | VERIFIED (list) | Rules only in words: one requirement per item; ambiguity open only when a stakeholder can settle it; quote length ≤ 300 is enforced in code. Moved to code or to a fixed check: never invent a number (C08), cover the idea (C07), every requirement traced (T03), a need of the idea reaches an analyzed requirement (427ff40e), an assumption is not a source (67ae0b4d) | | f877725f, 427ff40e |
| D3.6 | BROKEN → fixed | Contract conflicts found by live runs: analyst v4 said a need of the idea stays open while the trace law needs an analyzed requirement (Q2 REQ-014); the engineer was told to cite latent needs and assumptions (Q3 REQ-018/019); the engineer could ask once per run, so rework decisions were written "asked at the review" and never asked (Q2 VAL-014/015); the analyst marked needs promoted with nothing derived (Q4, eight requirements untraced) | contract conflict, blind check | 1d03c424, 2088fb2b, 67ae0b4d, 427ff40e |

## Domain 4 — Artifact and state semantics

| id | state | evidence | class | fix commit |
|---|---|---|---|---|
| D4.0 | BROKEN → fixed | Every engineer pass wrote every requirement again with the same words (Q6: five versions per item in one run), so the approval of a review did not hold. `write_or_update` keeps an unchanged item and its version; `tests/test_validation_rules.py::test_the_same_words_written_again_are_no_new_version` | bookkeeping | a2a451e1 |
| D4.1 | VERIFIED | Nodes read the latest artifact of a kind (`sink.read_artifact`) and `live_items` drops superseded rows; a story kept pointing at a replaced requirement: fixed, `tests/test_trace_bookkeeping.py::test_no_story_points_at_a_requirement_that_was_replaced` | bookkeeping | 2f19c778 |
| D4.2 | BROKEN → fixed | Agent writes now refuse a cycle of an acyclic link type (`features/artifacts/service.py` `add_link`, `link_rules.has_cycle`); `tests/test_run_machinery.py::test_an_agent_cannot_write_a_loop_of_links_that_must_not_loop` | blind check | 39807d55 |
| D4.3 | BROKEN → fixed | Issues were never closed and were re-counted. Now each pass settles every previous issue (`_carry_previous`, `nodes.py:3609`): fixed only on the validator's verdict, or for a code issue when the code no longer finds it; otherwise carried with `supersedes`. `tests/test_validation_rules.py::test_an_issue_the_next_pass_does_not_settle_is_carried_into_its_report`. Residual risk: a model "fixed" can be wrong, but the whole checklist is judged again each pass | bookkeeping | f877725f |
| D4.4 | BROKEN → fixed | Links of a failed step survived (0 of 2811 links had a step; 22 live links from deleted items). `tests/test_run_machinery.py::test_the_links_a_failed_step_wrote_go_with_its_items`, `::test_a_step_lost_at_a_restart_leaves_none_of_its_writes`, `::test_a_link_a_later_step_removed_comes_back_with_the_documents` | bookkeeping | 39807d55 |
| D4.5 | VERIFIED (not deterministic) | Temperature 0.2 with no seed, live web search, the jev decision layer: same inputs give different items. Runs Q2–Q5 on one intent gave 19–22 requirements and different issues. Validation is not reproducible run to run; the checklist (C01–C10, T01–T05) is | | |
| D4.6 | BROKEN (low, filed) | Not atomic for an outside reader: the walk commits before each model call (`executor.py:223`). A crash leaves the items written so far visible until restart, when `recover_runs` takes them back (tested in D4.4) | — | — |

## Domain 5 — Run lifecycle and API truth

| id | state | evidence | class | fix commit |
|---|---|---|---|---|
| D5.1 | VERIFIED | queued → running → interrupted ⇄ running → succeeded / failed; cancelled from any unfinished status; at start `recover_runs`: running → failed (`server_restarted`), queued → started again, interrupted kept. No status entered and never left | | |
| D5.2 | BROKEN → fixed (additive API field) | A run with a failed validation ended `succeeded` with nothing to say so. `Run.validation_status` (`pass`/`fail`/null), column + migration `c5e9a1d3f720`, set by the executor from the last report of the run: `tests/test_run_machinery.py::test_a_run_says_whether_its_document_passed_the_validation`; migration parity in `tests/test_migrations.py` | missing state | 32910f7a |
| D5.3 | VERIFIED | Resume of a running run 409 (`router.py:530`), wrong interrupt 409 (`:540`), bad answer 422 (`:552`), another user's run 404 (`get_run_row`), retry of a project with an active run 409 (`:608`); tests in `tests/test_run_machinery.py` | | |
| D5.4 | BROKEN → fixed | A key reused with another body replayed the first response. `idempotency_keys.body_digest` (migration `d7f1b3c5e924`); another body answers 422: `tests/test_run_machinery.py::test_a_key_sent_again_with_another_body_is_refused` (was xfail strict) | brittle guard | 2e9e7cd5 |
| D5.5 | VERIFIED | `tests/test_run_machinery.py::test_a_message_sent_while_the_run_waits_is_delivered_after_the_answer` | | 543d876d |
| D5.6 | VERIFIED for item updates (as designed) | Runs of different threads of one project may run at the same time (`architecture/runtime.md` §6, `DATA_SHAPE.md`); a step's item update carries the version it read and a message that keeps moving fails the run with `item_conflict` (`tests/test_workflow.py::test_an_answer_that_keeps_moving_fails_the_run_with_item_conflict`). This audit first marked it broken without reading the design; the guard `7baeb8a3` was reverted (`bea7faf4`). Not checked: whether every write of a step, the content of an artifact included, carries a version | — | — |
| D5.7 | VERIFIED | The API exposes steps, items, interrupts with decisions, directives and state; `checkpoint_outcomes` is only in the saved step state, not in the state endpoint's values | | |

## Domain 6 — Measurement honesty

| id | state | evidence | class | fix commit |
|---|---|---|---|---|
| D6.1 | VERIFIED | Cost = catalog price × tokens the provider reports (`llm/usage.py:59` `cost_of`), not the provider's bill. Failed calls and retries count (`_invoke` records usage in `finally`) | | |
| D6.2 | OPEN | The experiment tables are in the report repository, outside this checkout; not checked | | |
| D6.3 | BROKEN → fixed | Search without a Tavily key fell back silently; now a warning (`tools/research.py`), `tests/test_research_tool.py`. The jev fallback was made loud earlier | blind check | 543d876d |
| D6.4 | BROKEN → fixed | `docs/workflow/README.md` said the engineer never asks again and that a need of the idea reaches the specification as a latent need; corrected with the code | bookkeeping | 90337ee2, 67ae0b4d, 427ff40e |

## Live runs of this audit

Intent of Q1–Q5: the entertainment idea of the work order. Policy A: every pause answered with its
default.

| run | id | cost | wall | validation (issues pass 1 → pass 2) | what it showed |
|---|---|---|---|---|---|
| Q1 | 7482a3ec | $0.11 | cancelled at step 6 | — | analyst v4 asked for what its schema refused (D3.3) |
| Q2 | f13819a0 | $0.82 | 469 s | fail, 13 → 11 | REQ-014 untraced; rework could not ask (VAL-014/015) |
| Q3 | a3e8f494 | $0.90 | 533 s | fail, 9 → 4 | rework asked and closed 6 issues; assumptions cited as sources |
| Q4 | d5acaad9 | $0.86 | 483 s | fail, 18 → 16 | needs of the idea marked promoted with nothing derived |
| Q5 | 412fb76a | $0.97 | 564 s | fail, 9 → 6 | every trace check passes; the six issues are defects of the document |
| D1 (dental) | 85573e32 | $1.04 | 593 s | fail, 10 → 3 | every trace check passes; three defects of the document (fee amount, fee vs credit, "credit" for two things) |
| Q6 | b23a9e11 | $0.92 | 533 s | fail, 4 → 4 | both highs fixed; the rework rewrote unflagged requirements and brought four new mediums |
| Q7 | bb1406e9 | $0.91 | 559 s | fail, 4 → 1 | one high left: a speed requirement with "the agreed time" and no number, its question never asked |

Eight runs, $6.53 in all (plus run 4162718e, $0.74, made by a person through the UI on the same server
during Q2, not part of this audit). The last two commits (`a2a451e1`, `32292f3e`) have not been
run live: the run cap of the work order was reached.

## Runs after the audit, past the run cap, on the user's instruction

| Run | Id | Cost | Wall | Validation | Notes |
|---|---|---|---|---|---|
| Q8 | dbc9f9f3 | $0.94 | 643 s | fail, 9 → 7 | two of the open issues were numbers the user had picked: the validator did not read the answers (fixed, `ca27149a`) |
| Q9 | 103e2e09 | $1.10 | 664 s | fail, 16 → 8 | with the answers read. Several open issues are decisions that never reached the user: a review asks at most three questions (`review.MAX_QUESTIONS`) and the first rework had eight to ask; its "asked" answers named requirements, so the questions of the issues were not put first (fixed after this run, not run live) |
| Q10 | 3d07bcc8 | $1.02 | 623 s | fail, 21 → 2 | with six questions for a rework (`7dddc4b6`); this rework needed three, so the larger room was not used. 18 of the 21 first-pass issues were stories missing: the first backlog call wrote one epic and no story, and its summary said twenty-one. The two issues left are medium, on requirements the first pass had read without reporting them |
| Q11 | d6aa9003 | $1.01 | 714 s | fail, 13 → 4 | with the second backlog call (`7ee2bd7c`). It fired in both backlog passes for requirements that had been replaced, a defect of that change (fixed after the run, not run live); the first call left no standing requirement out. Left: a story weaker than its requirement and the idea's "convenient" experience (both reported in the first pass, the second as low, which a rework does not take up, then raised to high), a repeated limit (low), and one new medium |
| Q12 | db891d09 | $1.05 | 631 s of model time | 11 → 2 | stopped at step 42 by `429 budget_exceeded` (the account's monthly budget, $20 by default; the driver kept sending the resume for about 27 minutes against the rule of the work order, and now stops at the first 429); continued after the user had the budget raised to $25. Delivered with 2 issues open (the mood rule of one requirement, two stories that copy its words), validation `fail`. Nothing was replaced and no issue was low, so C11 and the rework of low remarks were not exercised. Missed by the validator: the rework changed a requirement under its own key and dropped its condition, "when a person has recorded an interest", so that every recommendation must now match a recorded interest while its story keeps the condition. The default answer "find and open in the service" left playing inside the app out of scope, and check C07 passed |
| Q13 | cddfa1b9 | $1.04 | 783 s | 8 → 3 | delivered with 3 issues open, 1 of medium severity (nothing says what decides the position on the mood map, a view the idea does not ask for) and 2 of low, validation `fail`. Live for the first time: the earlier wording of 8 requirements rewritten by the rework stayed in the state over the pauses, C11 compared it and passed (reading the changes, each answers an issue of the first pass), and the state was cleared by the pass. Not exercised: the rule on defaults, since no question about playing inside the app was asked and the planner took the app's own catalogue. Missed by the validator: three requirements say that the explanation names mood and time, two that only the own catalogue is recommended or shown, and none says how a user is recognised or an interest is recorded, which the backlog step itself noted |
| Q14 | 2109fd03 | $0.06 counted | 20 min | — | three rework rounds asked; failed in the research step with `timeout`. The structured reply of `corpus_builder` ran into a loop of ". . ." twice, about 133,000 characters and nine minutes each, until the output token limit, and used up the 900 s of the step (seen once before, in an earlier server log). The provider reports no usage for such a call, so the cost above misses its tokens. Fixed: a looping reply is stopped while it streams (`llm/usage.py`, `tests/test_runaway_reply.py`), checked against a local endpoint with the real client |
| Q15 | 68e82675 | $1.13 | 732 s | 8 → 6 → 5 | three rework rounds, validation `fail`. **Unfixed defect found: a requirement cannot be withdrawn.** The rework asked whether to remove the confirmation of a recurring charge, since the app is free; the user's answer was to remove it, and the engineer could only write so in `out_of_scope`: its output has no way to take a requirement out, only to replace it, so REQ-011 stayed and contradicts the free price (high) to the end. C11 reported a real loss in the second pass (the rework had dropped that both behaviour and answers shape the next choice) and, in the third, still reported it after the next rework had written it back, with the older issue on observability carried the same way: on this reading two of the five open issues are stale judgements of the validator. No looping reply occurred |

Sixteen live runs on the audit's account, $13.90 as counted by the app. No run of the entertainment intent has passed, so A1 does not hold.

Open, a product decision: how a validation with more decisions than a review can ask comes to an
end. A larger cap or a second round of questions asks the user more; counting a decision that the
documents name as the author's default (which check C08 already allows) lets the report pass with
it listed. The validator did not apply that reading in Q9.

Chosen on 2026-11-29: a review of a validation rework asks up to six questions (`7dddc4b6`).

Open after Q10: nothing checks that the backlog covers the specification before it is validated, so
an answer that holds one epic costs a whole validation round; and a problem the validator first
reports in the last round has no rework left.

