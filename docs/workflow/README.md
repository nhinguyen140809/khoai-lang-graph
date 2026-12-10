# Workflow Definitions

The full workflow definition of each version of the agent workflow: its graph, the names its runs may store, and the schemas of its run parameters and of its state. One JSON file per workflow name and version.

Why the definition exists, and which data it governs, is in [Data shape: workflow vocabulary](../DATA_SHAPE.md#workflow-vocabulary). The endpoint that serves it is in [API design: workflow definition](../API.md#workflow-definition), and how the web app draws from it in [Web app](../architecture/web-app.md).

## Contents

- [Workflow Definitions](#workflow-definitions)
  - [Contents](#contents)
  - [1. Files](#1-files)
  - [2. Parts of a definition](#2-parts-of-a-definition)
  - [3. Version 1](#3-version-1)
  - [4. Rules a JSON Schema cannot express](#4-rules-a-json-schema-cannot-express)
  - [5. Where the definition lives in the code](#5-where-the-definition-lives-in-the-code)
  - [6. Adding a version](#6-adding-a-version)
  - [7. Open points](#7-open-points)
  - [8. Review checklist](#8-review-checklist)

---

## 1. Files

| File | Content |
|---|---|
| [`definition.schema.json`](definition.schema.json) | JSON Schema that every definition file follows: the parts of a definition and the fields of each part. It is the template for a new workflow or a new version |
| [`requirements_engineering.v1.json`](requirements_engineering.v1.json) | Version 1 of the requirements engineering workflow, complete |
| [`requirements_engineering.v2.json`](requirements_engineering.v2.json) | Version 2: the research stage (corpus builder, stakeholder miner) before the persona generator |
| [`requirements_engineering.v3.json`](requirements_engineering.v3.json) | Version 3, the current one: the user can change the interviewees, see [Version 3](#3a-version-3) |
| [`acts.catalog.json`](acts.catalog.json) | The acts that a client can show around the face of an agent while it works, each with a key, a title and a description. A stage and a tool name acts by key in their `acts`. The catalog is the list of keys; how an act looks is the business of the client |
| [`assistance.v1.json`](assistance.v1.json) | The workflow that answers a message about the app and not about the requirements work: one agent, `assistant`, in one stage, with the reads it may make declared in `tools` (the same fields as the tools below, so a client shows a use of one as it shows a use of any tool) and `max_reads` in its run parameters, which says how many reads one message may make. It has no artifact kinds, item kinds or link types, so the schema does not ask for any |
| [`commands.catalog.json`](commands.catalog.json) | The commands that the assistant may ask a client to run once it has answered a message, each with a key, a title, a description for the model and `needs`, which says what the server checks before the command leaves: nothing (`none`), a document of the project (`artifact`), an item of the project (`item`) or a review that waits (`review`). The catalog is the list of keys; what a command does is the business of the client |
| [`prompts/`](prompts/) | The template of a prompt file and the prompt of the analyst as a complete example. The format is described in [Prompts](../architecture/prompts.md) |

A definition file has the same content as the response of `GET /api/v1/workflow/definition?version=` for that version.

## 2. Parts of a definition

| Part | Holds | Used by |
|---|---|---|
| `name`, `version`, `description` | Which workflow and which version | Every run stores `name` and `version` as `workflow_name` and `workflow_version` |
| `entry` | The node at which the first run of a project starts, the node at which every later run starts, and the node a run goes to after any node when user messages are pending | The run executor |
| `agent_roles` | Every agent role, with a label, a description and the version of its prompt file | Model settings per role; run steps and origins; the Vocabulary check; the prompt each agent node loads, see [Prompts](../architecture/prompts.md) |
| `stages` | Every stage, in workflow order, as a flat list. A stage has a `title` for the user, an `internal` flag, a `parent` that makes the stages a tree and, optionally, `acts` that a client shows around the agent while the stage runs | `current_stage` of a run and a thread; the status bar and the progress view, which show the titles and skip the internal stages. The progress view shows the stages nested under a stage as its sub-steps, and the subjects of a stage that an artifact kind `one_per_subject` names as its sub-steps too, one after another |
| `nodes` | Every node of the graph. `kind` is `start`, `end`, `agent`, `checkpoint` or `control`. An agent node names its agent role; a checkpoint node holds the `title` shown to the user, the prompt, the kinds of the artifacts under review, whether edits are allowed, the options, the questions asked every time, and whether an agent may add questions at run time | The graph view; the interrupt a checkpoint creates; the list of reviews the user may turn on in the run settings |
| `edges` | Every edge, with its label, whether it is conditional, and the checkpoint option that leads along it | The graph view; the edge a run follows after an answer |
| `artifact_kinds` | Every artifact kind, with its content schema version, the stage that produces it, how many a project may have, the kind of its subject item, and the item kinds it contains | The checks Item in artifact, One artifact, Subject item and Section placement; the order of artifacts in the API |
| `item_kinds` | Every item kind, with its content schema version and, for a kind that records a problem to settle, the field of its content that says whether it is still open and the link types that tie it to the items it is about and to the people it involves | The Content check; `GET /artifact-kinds`; the list of open issues |
| `persona_aspects` | The first tier of the aspects that every persona is scored on from 1 to 5: a key, a title, what it measures and what the scores 1 and 5 mean. The second tier is proposed by the planner in the plan, see [Data shape: persona aspects](../DATA_SHAPE.md#persona-aspects) | The persona generator, the interviewer and the persona agent |
| `link_types` | Every trace link type, with the pairs of item kinds it may connect, whether it must stay free of cycles, and whether only the agents create it (`agent_only`) | The checks Link type and No cycle; the link types that the user may choose when linking two items |
| `tools` | Every tool an agent may use while it works, each with a title, a description, the line that stands for its uses in a row (`uses.one` and `uses.other`, where `{count}` is their number) a mark from a fixed set and, optionally, `acts` that a client shows around the agent while a use of the tool runs. The description that the model reads lives in a file beside the code of the tool, as a prompt does | The `tool` of a note of a step, which must name one of them; the words and the mark that a client shows for the uses of a tool |
| `value_lists` | Every named list of allowed values for a content field, each value with a title and a description. A content schema names the list with `x-value-list` instead of an `enum`, because the list may change between experiments | The Content check; the schemas served by `GET /artifact-kinds`; the output format and the prompts of the agents; the metrics of the research track |
| `directive_kinds` | Every directive kind, with its item roles and the schema of its `details` | The Directive check |
| `export_templates` | Every export template, with the artifact kinds it is built from and the formats it can be produced in | The export endpoint |
| `run_parameters_schema` | JSON Schema of `parameters` in the run configuration, with the default of each parameter | Validation of the run configuration; the run settings form |
| `state_schema` | JSON Schema of the workflow state | The state endpoints; the state panel |

The checks named in this table are those of [Data shape: integrity rules](../DATA_SHAPE.md#integrity-rules). Each check function in `domain/` receives the part of the definition it needs as an argument.

In `link_types`, `any` stands for every item kind except `section`, which is never the source or the target of a link, and `same` for the kind of the source.

## 3. Version 1

[`requirements_engineering.v1.json`](requirements_engineering.v1.json) contains 9 agent roles, each at prompt version 1, 12 stages, 15 nodes, 25 edges (the version 2 of the definition has 36 edges, which add the option `other` to each checkpoint and the `ask` checkpoints that put the questions of the agents to the user), 7 artifact kinds, 12 item kinds, 10 link types, 5 value lists, 2 directive kinds, 5 export templates and 4 run parameters.

The values come from the tables of the [data shape](../DATA_SHAPE.md) and from the [agent workflow diagram](../architecture/README.md#5-agent-workflow): the nodes and edges are those of the diagram, and the item kinds and schema versions are those of the [content schemas](../schemas/README.md). The values that appear in neither are proposals, listed in [Open points](#7-open-points).

An abridged example, the node `checkpoint_analysis` and the edges that leave it:

```json
{
  "nodes": [
    {
      "id": "checkpoint_analysis",
      "kind": "checkpoint",
      "label": "checkpoint_analysis",
      "stage": "analysis_review",
      "prompt": "Review the requirements analysis. Accept it, or reject it with feedback.",
      "review_artifact_kinds": ["requirements_analysis"],
      "allow_edits": true,
      "options": [
        { "key": "accept", "label": "Accept", "requires_feedback": false, "approves": true, "is_default": true },
        { "key": "reject_reanalyse", "label": "Reject and re-analyse", "requires_feedback": true, "approves": false, "is_default": false },
        { "key": "reject_reinterview", "label": "Reject and re-interview", "requires_feedback": true, "approves": false, "is_default": false }
      ],
      "questions": [],
      "agent_questions": false
    }
  ],
  "edges": [
    { "source": "checkpoint_analysis", "target": "requirement_engineer", "label": "accept", "conditional": true, "option": "accept" },
    { "source": "checkpoint_analysis", "target": "analyst", "label": "reject + re-analyse", "conditional": true, "option": "reject_reanalyse" },
    { "source": "checkpoint_analysis", "target": "rework_elicitation", "label": "reject + re-interview", "conditional": true, "option": "reject_reinterview" }
  ]
}
```

## 3a. Version 3

Version 3 keeps every part of version 2, adds edges, one node (`spec_check`) and new prompt versions, so that what the user answers reaches the step it decides and each review shows a document that no later step rewrites behind the user:

| Change | Why |
|---|---|
| Edge `ask_personas → persona_generator`, taken when the user answered a question about the interviewees, a default answer included; the numbers of the research, which the server asks, count only when changed | In version 2 the answers to the questions about the interviewees reached only the interviewer, which cannot make a persona, so an answer such as "add interviewees for the types no document covers" changed nothing |
| Edge `ask_spec → requirement_engineer`, taken when the user answered the questions about the specification, a default answer included | The questions of the requirement engineer are the decisions its specification left open. In version 2 the answers reached only the backlog manager, so the backlog took the answer while the specification kept the open wording, and the validator failed the two for disagreeing |
| Edge `intent_router → persona_generator` | A request at the review of the personas ("something else") went to the intent router, whose targets had no step that makes personas |
| `persona_generator` prompt 5 and `persona` version 3 | Prompt 4 and the face of a persona came with version 2 while this version was written. Prompt 5 is that prompt 4, which picks a face from the catalog, with the inputs and rules that this version adds to the persona generator | Merge of the face of a persona, 2026-11-30 |
| `persona_generator` prompt 5, with a `directive` input | The persona generator read no instruction at all; on a second pass it follows the directive. A step that the user has answered asks no question again, so each edge back is taken once |
| `target_personas_num` up to 15, as the most interviewees; the planner names the kinds of people and their views; `persona_generator` 5 writes one persona for each view the observations record | The planner was asked for one person of each kind and proposed 3 to 5, so runs heard one kind from one side or not at all | Runs of 2026-11-29 and the decision of the user, 2026-11-30 |
| `intent_router` prompt 3 | Knows the new target, and routes a message about who is interviewed to it |
| `analyst` prompt 3, then 4 with an `idea` input | Prompt 3: the quote of a `derived_from` link is copied from the statement of the raw requirement, not from the interview; quoting the interview was the most frequent rejected quote on real runs. Prompt 4: the analyst reads the idea of the user, and a part of it that no interviewee spoke about becomes a latent need from the idea, promoted in the same answer into an analyzed requirement (what the user's answers to the questions about the idea state counts as the idea, not as an assumption), so it reaches the specification; a need of the idea that no analyzed requirement is derived from, whatever its disposition, is asked for once more by key in the same step; one still carried by nothing is set back to `open`, and the step says so |
| `requirement_engineer` prompt 3, with an `idea` input | The engineer never saw the idea: on real runs the specification followed the interviews wherever the research had taken them, and put the core of the idea (its recommendations) out of scope. It now covers every part of the idea, or leaves one out only as a decision with a reason. Its derived-from list names analyzed requirements; a cited latent need is replaced by the analyzed requirements made from it, a cited assumption by the analyzed requirements it concerns, and a source that is neither is dropped with a note of the step. It asks the user each time it is sent to work (by the first pass, a review or a failed validation), never twice in a row from its own answers, and never a question already answered. A rework after a validation answers every blocking issue by key (`changed`, `asked` or `decided`) and rewrites only what the issues flag; the step says when an issue is left unanswered or an answer names nothing the pass wrote or asked, and the questions that decide an issue go first. In that rework a change to a requirement no issue flags is not written (the review of a user and a message are not held to it), and a requirement written again with the same words keeps its version |
| `validator` prompt 3, with `idea`, `checklist` and `previous_issues` inputs | The validator chose its own checks, so each pass looked at different things: a second pass found contradictions in words the first had read and passed, and its report looked worse while the document had improved. It now judges the same checklist every pass (`agents/requirements_engineering/validation.py`, checks C01–C11), reads the idea of the user (check C07: every part is covered or stated out of scope), and settles each open issue of the last pass as fixed or still open |
| `validator` prompt 3, `decisions` input | The validator read the idea but none of the user's answers, so a number the user picked at a question of the review (run Q8: "at least 95 of 100 requests", "more than four kinds") was sent back as one no source gave, and the rework could never satisfy check C08. It now reads every answer of the run that the user gave, one line each; an answer the run took by itself is left out, and C08 counts a number picked there as having a source | Run Q8 of the audit of 2026-11-29 |
| Edges `ask_analysis → analyst` and `ask_analysis → rework_elicitation`; every question of the analysis settles an open point and offers to leave it to the interviewees | The answers waited for the specification, so the review of the analysis showed a document without them, and questions that settled nothing, or that only an interviewee could answer, were put to the user | Live runs of 2026-11-29 |
| Node `spec_check` between `ask_spec` and `checkpoint_spec`, and `validator → backlog_manager` in place of `validator → requirement_engineer` | The first validation came after the approval and, in the runs on record, failed every time, mostly on the specification, which was then written again although the user had approved it. The specification is now checked and repaired once before the review; after it, only the backlog goes back | Live runs of 2026-11-29 |
| `persona_generator` 5 reads the interviewees that stand, with `replaces`, `user_words` and `removed` in its output | A request to add two interviewees wrote the whole catalog again and dropped people nobody had named | Live runs of 2026-11-29 |
| Six questions in the review of a validation rework | A review carried at most three questions, and the first rework of run Q9 had eight decisions to ask: those left out stayed open and failed the next validation. The review of a rework that a failed validation sent back carries up to six, the question of the most severe issue first; every other review keeps three | Run Q9 of the audit of 2026-11-29, chosen by the user |
| A second call of `backlog_manager` for what the first left undone | The first backlog call of run Q10 wrote one epic and no story, and nothing looked until the validator used a whole round on it; the rework of run Q11 left the story an issue flagged as it was. After the backlog is written the node asks once more, naming by key the standing requirements with no item and, in the rework of a failed validation, the items an issue of high or medium severity flags that are unchanged. Only those items are written; what is still left is said in the step and found by the validator | Runs Q10 and Q11 of the audit of 2026-11-29 |
| The remarks of low severity in the rework | They were only counted, so the rework could not fix them; in run Q11 the next validation judged one high, with no round left. The directive lists them after the issues that block, the rework answers them by key like the others, and it is still held to the items the issues flag | Run Q11 of the audit of 2026-11-29 |
| `validator` prompt 3, `replaced` input and check C11 | In run Q11 a rework replaced "recommend content that fits the time the person has" with "offer a choice of time values": the behaviour the idea asks for left the specification, and the validator, which reads only the standing requirements, passed the check of the idea over it. It now reads the replaced requirements and checks that what they required is still required or dropped on purpose; the engineer is told a replacement keeps it. A requirement changed under its own key has no replaced text, so only the instruction covers that case | Run Q11 of the audit of 2026-11-29 |
| Check C11 also covers a requirement rewritten under its own key | In run Q12 the rework changed "when a person has recorded an interest, recommend content on it" into "every recommendation is content on a recorded interest" under the same key, and no check could see it. The engineer keeps, in a runtime channel of the state, what each requirement said before the rework of a failed validation wrote it again; the next validation reads it in `replaced` and C11 also asks that the conditions stay. A change that a review or a message of the user asked for is not compared | Run Q12 of the audit of 2026-11-29 |
| Every instruction of the user reaches the step that works again | A step read the feedback of an earlier review in the place of what a later message asked, a second message took the place of the first, and a new analysis did not read the answers given before the review that sent it back. A step that works again now reads what every message of the run asked, the latest rework instruction and what was written at its latest review; the analyst and the interviewer also read the answers about the analysis |
| The `decisions` of the validator hold every word of the user | It read only the answers to questions, not what was written at a review or asked in a message, so a part the user asked to leave out could be sent back as missing (C07) and a number they wrote as one without a source (C08) |
| A requirement can be taken out (`withdrawn` of the engineer) | The engineer could only add or replace: in run Q15 the user answered "remove the recurring-charge requirement", the engineer could only name it in `out_of_scope`, the requirement stayed and its issue could never be fixed. A withdrawal quotes the words of the user, or merges a flagged requirement into one that says it; the backlog drops what implemented only it, and the validator reads why nothing stands in its place |
| Every request of the user is answered (`requests` of the engineer) | Only the issues of a validation had to be answered: a model could read a request and go on as if it had not, and nobody was told. The server holds each answer to what the pass changed, asks again for what is open and says at the end of the run what was never confirmed |
| What the user wrote, edited or deleted stands | A rework wrote the agents' words over an edit of the user and created a deleted requirement again, and nothing told the agents about either. A persona deleted at its review failed the run at the interview, and one added there was never interviewed. The backend now holds every writing step to the user's changes and says in a note what it did not write |
| The backlog manager reads the standing requirements | It was given the replaced and withdrawn ones too, and could write stories for them |
| Every step answers the requests sent to it (`requests` of `planner` 3, `persona_generator` 5, `analyst` 4, `requirement_engineer` 3, `backlog_manager` 3) | Only the requirement engineer answered, so a request about the plan, the interviewees, the analysis or the backlog was never confirmed, and one about the backlog was listed as open although the engineer cannot act on it. Each request now belongs to a step, which says what it did, and the engineer passes one about the backlog on |
| A backlog item can be taken out (`withdrawn` of `backlog_manager` 3) | The backlog manager could only add or replace, so a request to remove a story had no way to be met. The only item of a requirement stays, with the reason told to the user |
| A plan made again rewrites the documents of the project | A message routed to the planner failed the run on every project that had a plan: the step created a second plan, and the research a second corpus, where a project holds one |
| What the user decided holds in later runs | Each run started with an empty state, so every answer and review of an earlier run was forgotten: a later pass could undo a decision, and the validator reported a number the user had picked as one nobody gave |
| The router never skips the step that was about to run; a retry keeps later requests | A second message routed to a later step jumped past the work an earlier one asked for, and a retry from an earlier step forgot what was asked after it |
| A default never takes away a part of the idea (`analyst` 4, `requirement_engineer` 3) | In run Q12 the question whether the app plays content or opens it elsewhere had "open in the service" as its default, so a user who went with the defaults lost "watch videos in a single application". Both prompts now say that such a choice is offered but is never the default. It is an instruction: no code can tell which choice narrows an idea. The `planner` prompt, already on `main`, is unchanged | Run Q12 of the audit of 2026-11-29 |
| Node `ask_open_issues` after `validator`, with edges to `requirement_engineer`, `backlog_manager` and the end; open issues listed at `checkpoint_analysis` and `checkpoint_spec` as questions with `about` | A run whose documents did not pass ended and asked the user to write the fixes in a message, and a review that asked for changes had one box for everything, so the user had to remember what was open. The open issues are now listed where the user decides, each with an answer of its own that may be left empty; the code writes the questions, holds the step that fixes to the issues answered, and refuses an approval that would drop a note. An approved specification still changes only with the user's words, and they review the change |
| The loop of checks ends: one full review, then verification; remarks that block nothing; two repairs for a point, then the user decides it; the changes the user asks for are verified; the verdict comes from the blocking points (`agents/requirements_engineering/rounds.py`) | Every check reviewed the whole specification again and found new points of medium severity in words it had passed, so a run did not reach a pass although the user answered each point: in the run on record, the 15 checks after the first writing gave 38 findings, none of high severity, and stopped for the user 15 times | Live run of 2026-11-30 |
| Only a fact the code holds blocks; the questions of the analysis are one round; a point the user answered is not asked again; an item that stands on a decision of the user is changed only for a request about it; the analyst can take an item out | Three real runs ended, but each asked again what was answered: the points a model finds change from one check to the next, so waiting for them did not converge. In the same runs a choice of the default did nothing, decided items were replaced, and removals were reported that had not happened | Test runs of 2026-12-01 and the decision of the user |

The validation report of version 3 holds, in a fixed order, the eleven checks the model judges and six checks the code makes from the items and their links: every requirement has a story (T01), every story a requirement of the specification (T02), every requirement comes from an analyzed requirement (T03), no story points at a replaced requirement (T04), every requirement can be tested (T05), and every epic holds at least one user story (T06). A check the model leaves out is `failed`. The verdict is `pass` when no open issue blocks, which the server decides from who found the issue, the code or the model, and what the user decided about it, see [what a check blocks](../architecture/runtime.md#what-a-check-blocks); a check that failed with no blocking issue behind it becomes an issue of its own. The decision layer may pass a failing report only when the code found nothing and no issue is of high severity; when it doubts a passing report, the doubt is said in a note of the step and the verdict stands. An issue of the last pass is closed as `fixed` only when the new pass says so (or, for an issue of the code, the code no longer finds it); any other is carried into the new report, and the carried issue `supersedes` the old one, so no problem leaves a report by being forgotten and none is counted twice.

## 4. Rules a JSON Schema cannot express

These rules relate parts of one definition to each other, or a definition to the content schemas. A test of the backend checks them for every definition version.

| Rule | Detail |
|---|---|
| Unique names | Keys of agent roles, stages, link types and export templates, ids of nodes, and kinds of artifacts, items and directives are unique in their list |
| Stage tree | The `parent` of a stage is null or the key of a stage listed before it, so the stages form a forest with no cycle. A node and an artifact kind name a stage that has no children |
| Start and end | Exactly one node of kind `start` and one of kind `end` |
| Known names | Every stage, agent role, node, artifact kind and item kind that a part names is defined in the same definition. A link pair never names `section` |
| Value sources | Every `x-value-from` in the content schemas that the definition uses names an artifact kind whose `per_project` is `one`, and a field of its content schema that is a list of strings |
| Value lists | Keys of the lists and of the values inside each list are unique. Every `x-value-list` in the content schemas that the definition uses names one of its lists |
| Roles in use | Every agent role is the role of at least one agent node |
| Options and edges | Every option of a review checkpoint leads along exactly one edge of that checkpoint, every edge leaving it names one of its options, and it has exactly one default option. An `ask` checkpoint has no option: the user answers its questions only. One edge leaves it, with no option, to the node that follows; a second edge, also with no option, may go back to the agent whose questions it asks, taken when an answer changes what the agent proposed (version 3: `ask_personas → persona_generator`), and a third to another round of interviews, taken when the user leaves a point to the interviewees (version 3: `ask_analysis → rework_elicitation`) |
| Purpose | A checkpoint has `purpose` `review` (documents under review, no question of the agent; the default) or `ask` (questions of the agent, no document under review). An `ask` may name the review that follows it in `asks_before`; the questions are then those that the agent wrote for that review. Without it, the questions are those that the agent of the step before the checkpoint wrote: `checkpoint_plan` asks the few questions the planner chose from the idea of the product, and the run returns to the planner to write the plan from the answers. `ask_message` asks the questions that the intent router chose when a message is too unclear to act on, and the run returns to the router, which reads the message with the answers. |
| Questions | A checkpoint has at least one option, one question, or `agent_questions` set. Question keys are unique in the checkpoint. A `single_select` or `multi_select` question has at least two choices, and a question of another type has none. `min_selected` and `max_selected` are set only on `multi_select`, with `min_selected <= max_selected <=` the number of choices when both are set. `default_answer` is null only for a question that is not required; otherwise it is a valid answer to the question, and it never contains a choice that requires text |
| Known acts | Every key in the `acts` of a stage or a tool is the key of an act in [`acts.catalog.json`](acts.catalog.json). Keys of the acts in the catalog are unique. A stage that is `internal` names no act. The acts of a tool run in place of the acts of its stage while a use of the tool runs |
| Known commands | Keys of the commands in [`commands.catalog.json`](commands.catalog.json) are unique, and `needs` of each is `none`, `artifact`, `item` or `review`. A command that an answer of the assistant names must be one of them; the server drops one that is not |
| Catalogs agree with their clients | Every key of `acts.catalog.json` is an act that the web app draws, and every key of `commands.catalog.json` is a command that it runs, and the other way round. The frontend checks this against these files on every change to them or to its own code, so that a key added here fails its checks until it is built there |
| Items have a home | Every item kind is contained in at least one artifact kind |
| Subject item | `subject_item_kind` is set exactly when `per_project` is `one_per_subject` |
| Schemas exist | Every artifact kind and item kind has a content schema at the version given |
| Prompts exist | Every agent role has a prompt file at its `prompt_version`. In these docs only the analyst prompt is written, so the rule applies to the code |
| Valid schemas | `run_parameters_schema`, `state_schema` and every `details_schema` are valid JSON Schemas, and the parameter defaults are valid against `run_parameters_schema` |

A property of `run_parameters_schema` may carry the keyword `x-ui-audience`, which says who is shown it in the run settings: `developer` for a parameter that only the developer view shows, and no keyword for a parameter that every view shows. The keyword only decides what a screen shows: the run configuration is checked, resolved and stored the same whatever it says, so adding or removing it changes no data and needs no migration. A parameter that the user view hides takes its value from the project, the settings of the user or its `default`.

`max_personas` not lower than `target_personas_num` is a rule between two parameters. JSON Schema in the form used here cannot express it, so the run configuration check applies it, as the description of the parameter states.

## 5. Where the definition lives in the code

**These files are the source.** The backend carries a copy of each published version in
`backend/src/khoailanggraph/agents/requirements_engineering/definition.v<N>.json`, and
`backend/scripts/sync_from_docs.py` copies them there after a change here; `tests/test_schema_parity.py`
fails when the two differ. `definition.py` beside the graph reads the copy and offers the accessors
that the workflow uses, so the code never re-declares a name that a file here holds.

| Part | Source in the code |
|---|---|
| `nodes` and `edges` | Read from the compiled graph, so the graph is the only source of its structure. The definition adds the label, the stage, the agent role and the checkpoint data of each node, and the label and option of each edge |
| `item_kinds`, `artifact_kinds` schema versions | Refer to the content models of `domain/` |
| `run_parameters_schema`, `state_schema` | Generated from the Pydantic models of the run parameters and of the state |
| Every other part | Written in `definition.py` |

A sketch of the code; the names are not fixed:

```python
DEFINITION_V1 = WorkflowDefinition(
    name="requirements_engineering",
    version=1,
    graph=build_graph,  # nodes and edges are read from the compiled graph
    entry=Entry(first_run="intent_router", later_runs="intent_router", pending_messages="intent_router"),
    agent_roles=[AgentRole("planner", "Planner", "Turns the intent into an elicitation plan.", prompt_version=1), ...],
    stages=[Stage("intent_routing", "Handling your request", internal=True, parent=None), ...],
    node_data={
        "checkpoint_analysis": Checkpoint(
            stage="analysis_review",
            prompt="Review the requirements analysis. Accept it, or reject it with feedback.",
            review_artifact_kinds=["requirements_analysis"],
            allow_edits=True,
            options=[Option("accept", "Accept", requires_feedback=False, approves=True, is_default=True), ...],
        ),
        ...
    },
    item_kinds={"section": 1, "persona": 1, ...},  # kind to content schema version
    run_parameters=RunParametersV1,  # Pydantic model
    state=StateV1,  # Pydantic model
    ...
)
```

A check in continuous integration exports every definition and fails when the result differs from the committed file, so a change of the workflow is visible in review.

## 6. Adding a version

1. Copy the newest file to `<name>.v<n+1>.json`, set `version`, and make the change. A published file is never edited, because runs refer to it and clients cache it without expiry; this applies to a label or a prompt as well.
2. A new item kind, a new artifact kind, or a new schema version of one, needs its content schema first, see [Content schemas: changing a schema](../schemas/README.md#changing-a-schema).
3. Check the file against `definition.schema.json` and the rules of [section 4](#4-rules-a-json-schema-cannot-express).
4. New runs use the new version. Runs of earlier versions keep theirs; a write made by the user outside a run uses the newest.
5. The tables of the [data shape](../DATA_SHAPE.md) describe version 1. When a later version becomes the one the product runs, update them.

A new workflow, with another `name`, starts from `definition.schema.json` and `requirements_engineering.v1.json` in the same way, at version 1.

## 7. Open points

1. **Export formats.** The formats of each export template are proposed here; the data shape lists the templates and the formats, but not which format goes with which template.
2. **Run parameters.** The defaults and the upper bounds of the parameters are proposed here, to keep the cost of a run bounded.
3. **Edits at the analysis and specification checkpoints.** The proposed architecture shows modify only at the persona checkpoint. `allow_edits` is true at the other two as well.
4. **Prompts of the checkpoints.** The prompt texts are proposed here.
5. **Edges after the validator.** Both are assumed, as in [Architecture: open points](../architecture/README.md#9-open-points).
6. **Item kinds per directive item role.** An item role names no item kind, so `addressed_to` is not limited to personas by the definition.

## 8. Review checklist

- [ ] Every name of version 1 in the data shape appears in the file, and no other name does
- [ ] The nodes and edges match the agent workflow diagram
- [ ] Every item kind and artifact kind has a content schema at the version given
- [ ] Every checkpoint option leads along exactly one edge
- [ ] The file is valid against `definition.schema.json`
