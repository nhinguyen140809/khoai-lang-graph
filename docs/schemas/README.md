# Content Schemas

The exact definition of the `content` of every artifact kind and every item kind, one JSON Schema file per kind.

What an artifact and an item are, and the fields they have outside `content`, is in [Data shape: two levels](../DATA_SHAPE.md#two-levels-artifact-and-item). The meaning of each field is in the field tables of that document; the files here fix the names, types, allowed values and which fields are required.

## Files

```text
schemas/
├── artifacts/
│   ├── elicitation_plan.v1.json
│   ├── persona_catalog.v1.json
│   ├── persona_catalog.v2.json
│   ├── research_corpus.v1.json
│   ├── interview_transcript.v1.json
│   ├── requirements_analysis.v1.json
│   ├── requirement_specification.v1.json
│   ├── product_backlog.v1.json
│   └── validation_report.v1.json
└── items/
    ├── section.v1.json
    ├── persona.v1.json
    ├── persona.v2.json
    ├── persona.v3.json
    ├── source_document.v1.json
    ├── stakeholder_observation.v1.json
    ├── interview_message.v1.json
    ├── raw_requirement.v1.json
    ├── analyzed_requirement.v1.json
    ├── latent_need.v1.json
    ├── assumption.v1.json
    ├── ambiguity_issue.v1.json
    ├── conflict.v1.json
    ├── spec_requirement.v1.json
    ├── backlog_item.v1.json
    └── validation_issue.v1.json
```

| Level | Kind | File | Key prefix | Inside artifact kind |
|---|---|---|---|---|
| Artifact | `elicitation_plan` | [`artifacts/elicitation_plan.v1.json`](artifacts/elicitation_plan.v1.json) | - | - |
| Artifact | `persona_catalog` | [`artifacts/persona_catalog.v1.json`](artifacts/persona_catalog.v1.json), version 2 from workflow definition version 2: [`v2`](artifacts/persona_catalog.v2.json) | - | - |
| Artifact | `research_corpus` | [`artifacts/research_corpus.v1.json`](artifacts/research_corpus.v1.json) | - | - |
| Artifact | `interview_transcript` | [`artifacts/interview_transcript.v1.json`](artifacts/interview_transcript.v1.json) | - | - |
| Artifact | `requirements_analysis` | [`artifacts/requirements_analysis.v1.json`](artifacts/requirements_analysis.v1.json) | - | - |
| Artifact | `requirement_specification` | [`artifacts/requirement_specification.v1.json`](artifacts/requirement_specification.v1.json) | - | - |
| Artifact | `product_backlog` | [`artifacts/product_backlog.v1.json`](artifacts/product_backlog.v1.json) | - | - |
| Artifact | `validation_report` | [`artifacts/validation_report.v1.json`](artifacts/validation_report.v1.json) | - | - |
| Item | `section` | [`items/section.v1.json`](items/section.v1.json) | `SEC` | Every artifact kind with items, except `interview_transcript` |
| Item | `persona` | [`items/persona.v1.json`](items/persona.v1.json), version 2 from workflow definition version 2: [`v2`](items/persona.v2.json), version 3 (its face): [`v3`](items/persona.v3.json) | `PER` | `persona_catalog` |
| Item | `source_document` | [`items/source_document.v1.json`](items/source_document.v1.json) | `SRC` | `research_corpus` |
| Item | `stakeholder_observation` | [`items/stakeholder_observation.v1.json`](items/stakeholder_observation.v1.json) | `OBS` | `research_corpus` |
| Item | `interview_message` | [`items/interview_message.v1.json`](items/interview_message.v1.json) | Persona key, `#`, position | `interview_transcript` |
| Item | `raw_requirement` | [`items/raw_requirement.v1.json`](items/raw_requirement.v1.json) | `RAW` | `requirements_analysis` |
| Item | `analyzed_requirement` | [`items/analyzed_requirement.v1.json`](items/analyzed_requirement.v1.json) | `AR` | `requirements_analysis` |
| Item | `latent_need` | [`items/latent_need.v1.json`](items/latent_need.v1.json) | `LN` | `requirements_analysis` |
| Item | `assumption` | [`items/assumption.v1.json`](items/assumption.v1.json) | `ASM` | `requirements_analysis` |
| Item | `ambiguity_issue` | [`items/ambiguity_issue.v1.json`](items/ambiguity_issue.v1.json) | `AMB` | `requirements_analysis` |
| Item | `conflict` | [`items/conflict.v1.json`](items/conflict.v1.json) | `CONF` | `requirements_analysis` |
| Item | `spec_requirement` | [`items/spec_requirement.v1.json`](items/spec_requirement.v1.json) | `REQ` | `requirement_specification` |
| Item | `backlog_item` | [`items/backlog_item.v1.json`](items/backlog_item.v1.json) | `US` for a user story, `EP` for an epic | `product_backlog` |
| Item | `validation_issue` | [`items/validation_issue.v1.json`](items/validation_issue.v1.json) | `VAL` | `validation_report` |

## Checking the files

[`content-schema.meta.schema.json`](content-schema.meta.schema.json) is the schema of a content schema file: the keywords a file may use, the values of the `x-*` keywords, the fields every property needs, and which keywords belong to an artifact kind or to an item kind. Every file of this folder is valid against it.

Rules that relate a file to itself or to its name are not expressible in a JSON Schema. A test of the backend checks them for every file:

| Rule | Detail |
|---|---|
| Name | `$id` is `<artifacts or items>/<x-kind>/v<x-schema-version>`, the level matches `x-level`, and the file is `<x-kind>.v<x-schema-version>.json` |
| Every field is required | `required` lists exactly the names in `properties` |
| Field order | `x-ui-field-order` lists exactly the names in `properties` |
| Known fields | `x-ui-title-field`, `x-ui-role-field`, `x-ui-participants-field`, the `field` of `x-ui-avatar`, and every name in `x-ui-list-fields` is a property, except `key`, which stands for the key of the item, and is never the first name of the list. No property is named `key` |
| Sections and groups | Every name in `x-ui-sections` and `x-ui-group-by` is a property, no section names the title field or a name twice, every section has a title, and no section or list names a field with `x-ui-hidden` |
| Title of a navigable kind | When `x-ui-navigable` is `true`, the field that `x-ui-title-field` names is a short title: its description says it has at most 60 characters. The length is not a keyword of the schema, because the structured output of LLM providers does not accept it |
| Value lists | Every `x-value-list` names a list of the workflow definition that uses the file, and a field has either an `enum` or one of `x-value-list` and `x-value-from`, never both |
| Values of an enum | `x-ui-values` names every value of the `enum` except null, and no other |

## Conventions

| Rule | Detail |
|---|---|
| Dialect | JSON Schema draft 2020-12 |
| One file per kind and version | `<kind>.v<version>.json`. A file is never edited after it is in use; a change creates the next version, and the old file stays so that stored content can still be read. The exception is a change that does not change which content is valid: `title`, `description`, the display keywords, and the keywords below on keys, parents and lifecycle fields are edited in place |
| Self-contained | A file has no reference to another file. Fixed value lists, such as priority, are repeated in each file that uses them |
| Values from the project | A field whose allowed values come from the data of the project names their source with `x-value-from`: `"<artifact kind>.<field>"`, a list of strings in the content of an artifact kind that a project has once, for example `"elicitation_plan.stakeholder_types"`. A value written to the field must be in that list of the current artifact of the project; for a list field, every element. Unlike a value list, the allowed values differ from one project to another, so the backend fills in the `enum` from the project only when it gives the schema to an agent. Version 1 uses it for `stakeholder_type` of a persona, `uncovered_stakeholder_types` of the persona catalog, and `topic` of a raw requirement and of an interview message |
| Value lists | A field whose allowed values may change between experiments names a value list of the workflow definition with `x-value-list` instead of listing them in `enum`. When the backend serves a schema, or gives it to an agent as the output format, it fills in the `enum` from the definition version in use and adds the description of each value to the description of the field, so an agent reads what every value means. Version 1 has five: `priority`, `quality_category`, `ambiguity_type`, `conflict_type` and `validation_category`, see [Workflow definitions](../workflow/README.md) |
| Closed objects | `additionalProperties` is `false`; a field that is not in the schema is rejected |
| Every field is required | An optional field is required and nullable, written as a type list such as `["string", "null"]`. This is the form the structured output of LLM providers accepts |
| Plain values only | No field holds the id or key of another item, except the participants of a conversation: the system sets the `key` of a participant to the key of the item it is and its `item_id` to the id of that item, so that a message names its speaker and the participant opens its item. Relations between items are trace links, see [Data shape: traceability](../DATA_SHAPE.md#8-traceability) |
| Metadata | `x-level` (`artifact` or `item`), `x-kind`, `x-schema-version`, and on item kinds `x-key-prefix` or `x-key-within` |
| Keys of an item kind | `x-key-prefix` is the prefix of the kind, numbered in the project. When the prefix depends on a field, `x-key-prefix-by` names the field, the prefix for each of its values, and the counter that the prefixes share: `backlog_item` has `EP` for an epic and `US` for a user story, with one count for both. `x-key-within: "subject"` numbers the items inside the item that their artifact is about, as in `PER-001#12` for `interview_message` |
| Items inside items | `x-parent-by` says which items of a kind may be inside another item of the same kind: for a value of the named field, the value that the parent has. Version 1 uses it for a user story inside an epic. Without the keyword, only a section holds items of the kind |
| Lifecycle fields | `x-lifecycle: true` marks a field that says what happened to the item and not what it says. A new value for it keeps the item; a new value for any other field is a new item, see [a new version or a new item](../DATA_SHAPE.md#a-new-version-or-a-new-item) |
| Fields out of the search | `x-search-excluded: true` marks a field that a search of the items does not read, such as the whole text of a source. Without the keyword, a search reads every field of written text |
| Display keywords | `x-ui-*` and `readOnly` tell the client how to show and edit the content, see [display keywords](#display-keywords) |

Rules that a JSON Schema cannot express in the form LLM providers accept are checked by the application and written in the field description. They are:

| Kind | Rule |
|---|---|
| `analyzed_requirement`, `spec_requirement` | `quality_category` is set when `type` is `non_functional`, and null otherwise |
| `spec_requirement` | `fit_criterion` is set when `type` is `non_functional`, and null otherwise |
| `backlog_item` | `as_a`, `i_want` and `so_that` are set when `item_type` is `user_story`, and null for an epic |
| `ambiguity_issue`, `conflict` | `resolution` is set when `status` is `resolved` |
| `interview_transcript` | `stop_reason` is set when `status` is `completed` |

## Display keywords

The client renders and edits every kind from its schema, so a new kind or a new field appears in the web app without a client change. These keywords tell it how. The set below is exact; a client ignores a keyword it does not know.

At schema level:

| Keyword | Values | Meaning |
|---|---|---|
| `x-ui-display` | An artifact kind: `document`, `transcript`. An item kind: `heading`, `table`, `cards`, `transcript`, `profile` | How the content of the kind is shown. For an artifact, the layout of its document: `document`, its fields above its items; `transcript`, its items as a conversation between its participants, its fields that are separators after the last message and its other fields above the conversation. For an item: `heading`, a section heading with the items it contains; `table`, one row per item; `cards`, one card per item; `transcript`, the items in order, as the messages of a conversation; `profile`, items that are people: in a document one card per item with an avatar, and the page of one item as a profile, the avatar beside its title |
| `x-ui-media` | `text`, `diagram` | What the content of the kind is: text, or a diagram. A client draws a block of its own for each; a kind without the keyword is text |
| `x-ui-icon` | An icon name in lower case with hyphens, or `null` | The icon that a client puts on the block of the kind, such as `user` for a persona. `null`, or no keyword, gives the block no icon. the kinds that people read name one (`user` for a persona, `users` for a persona catalog); `interview_message` and `section` name none |
| `x-ui-avatar` | `{ format, field }`: `format` is `face`; `field` is one property name | The picture of one instance of the kind: the field it names holds a value that draws, today a face spec of the catalog of the faces. A kind without the keyword shows the icon of its kind instead, and an instance whose value is null shows the initials of its title |
| `x-ui-navigable` | `true`, `false` | Whether the items of the kind can be reached one by one: a row in the outline of the document that holds them, and a page of their own. `false` for items that are short enough to read in place in the page of the document. Item kinds only |
| `x-ui-title-field` | One property name | The field that names an item in lists, links, the outline and trace views. Item kinds only |
| `x-ui-role-field` | One property name | The field whose value is the key of the participant who says the words of a message, shown as the speaker of a transcript. Item kinds only |
| `x-ui-participants-field` | One property name | The field that lists the people of a conversation, the one who leads first: an object list whose entries have `key`, `name`, `role` and `item_id`. The participants who share the role of the first one are drawn on its side of the conversation, the others on the other side. Artifact kinds only |
| `x-ui-list-fields` | Property names, in order, and `key` | The fields shown as table columns, on a card, and on the card of a profile: the fields that read on one line under its title, then the others. `key` stands for the key of the item (`REQ-001`): a table shows it as a column at that place, a kind that does not name it shows no key column, and the key is never first, because it is not what the reader looks for first. Item kinds only |
| `x-ui-sections` | A list of `{ title, fields }` | Item kinds whose display is `profile`. The blocks of the page of one item: each has a `title`, a short and formal heading read by users, and the property names of its `fields`, in order. The title field and the fields of the line under the title (the one-line fields of `x-ui-list-fields`) are not in a block, a field is in at most one block, and a field in no block is drawn after the blocks |
| `x-ui-group-by` | One property name | Item kinds whose display is `cards`. The items of a run are drawn together, one card for each value of this property, headed by the value with the count of its items; each item is a row of the card, with the fields of `x-ui-list-fields` other than this one |
| `x-ui-field-order` | Every property name, in order | The order of the fields in the detail view and the edit form |

At field level:

| Keyword | Values | Meaning |
|---|---|---|
| `x-ui-widget` | `text`, `textarea`, `select`, `number`, `list`, `tags`, `object-list`, `separator`, `avatar-list`, `badge`, `rating-list`, `boolean` | The input used to show and edit the field: one line, several lines, a choice from the `enum` or from the values that `x-value-from` names, a number, a list of lines, a list of short tags, a list of objects with their own fields. `separator`: a value that marks a place of a sequence; in a transcript, a separator where the value of a message changes from the message before, or after the last message for a field of the artifact, and its value elsewhere; edited as its type. `avatar-list`: a list of people whose entries have a `name` and an `item_id`, each shown as an avatar and its name, which opens the item when it has one. `badge`: a choice from the `enum` or from a value list, shown as a badge. `boolean`: a yes or no. `rating-list`: a list of objects of which one field names what is rated (`x-ui-label-field`), one integer field holds the rating on the scale given by its `minimum` and `maximum` (`x-ui-value-field`), and an optional field says why (`x-ui-note-field`), and an optional field holds the heading of the group that an entry belongs to (`x-ui-group-field`: the entries are shown in one block for each group, the blocks side by side); each entry is shown as its label, a rating on its scale and its note, and edited as an `object-list` |
| `x-ui-values` | `{ <value>: { title, description } }` | Every value of the `enum` but null, with the label that users see and a sentence that says what the value means. The same two texts that a value list gives for its values |
| `x-ui-hidden` | `true` | The page of an item and its row, card or table in the document do not show the field. The content keeps it, and the edit form still has it. For data that other items already say, such as the keys that links name, or that the system keeps to check what a person wrote. A hidden field is in no `x-ui-sections` block and no `x-ui-list-fields` |
| `readOnly` | `true` | A standard JSON Schema keyword. The field is set by the system: the user cannot edit it, and the output format given to an agent leaves it out |

**Wording.** The `title` and the `description` of a field, the titles of the entries of a list, and the titles of the values of a list are read by users. They use formal but friendly words, the plain words of the user and not the terms of the system: "Comfort with technology", not "Tech comfort". A title is a short noun phrase. It has no phrasal verb and no spoken phrase, so "Influence on decisions" is better than "Has a say in the decision", and "Frequency of use" is better than "Would use it often". A description is a complete sentence with a subject and a verb. A key, an id or a field name is never shown as a label; a value that is stored as a key has a title for the user next to it.

A field without `x-ui-widget` is shown by its type. The label of a field is derived from its name, for example `fit_criterion` becomes "Fit criterion".

| Kind | `x-ui-display` | `x-ui-navigable` | `x-ui-title-field` | `x-ui-list-fields` |
|---|---|---|---|---|
| Every artifact kind except `interview_transcript` | `document` | - | - | - |
| `interview_transcript` | `transcript` | - | - | - |
| `section` | `heading` | `true` | `title` | `title` |
| `persona` | `profile` | `true` | `name` | `name`, `stakeholder_type`, `interview_status`, `background`, `goals` |
| `stakeholder_observation` | `cards`, grouped by `stakeholder_name` | `true` | `dimension` | `stakeholder_name`, `dimension`, `evidence`, `source` |
| `interview_message` | `transcript` | `false` | `content` | `turn`, `speaker`, `content` |
| `raw_requirement` | `table` | `true` | `title` | `title`, `topic`, `key` |
| `analyzed_requirement` | `table` | `true` | `title` | `title`, `type`, `priority`, `key` |
| `latent_need` | `table` | `true` | `title` | `title`, `confidence`, `disposition`, `key` |
| `assumption` | `table` | `true` | `title` | `title`, `validation_status`, `key` |
| `ambiguity_issue` | `table` | `true` | `title` | `title`, `ambiguity_type`, `status`, `key` |
| `conflict` | `table` | `true` | `title` | `title`, `severity`, `status`, `key` |
| `spec_requirement` | `table` | `true` | `title` | `title`, `type`, `priority`, `verification_method`, `key` |
| `backlog_item` | `table` | `true` | `title` | `title`, `item_type`, `priority`, `story_points`, `delivery_status`, `key` |
| `validation_issue` | `table` | `true` | `title` | `title`, `category`, `severity`, `status`, `key` |

`interview_transcript` names its participants with `x-ui-participants-field: participants`, and `interview_message` its speaker with `x-ui-role-field: speaker`. In version 1, `status` and `stop_reason` of an interview transcript and `turn` of an interview message are separators, `participants` of an interview transcript is an avatar list, and `interview_status` of a persona is a badge.

The fields marked `readOnly` in version 1 are `interview_status` of a persona, `participants`, `status`, `turn_count` and `stop_reason` of an interview transcript, and `iteration` of a validation report.

How the web app uses these keywords is described in [Architecture: web app](../architecture/web-app.md).

## Where the schemas live in the code

**These files are the source.** The backend carries a copy of each one in
`backend/src/khoailanggraph/modules/artifacts/domain/content/schemas/`, byte for byte, and
`backend/scripts/sync_from_docs.py` copies them there after a change here; `tests/test_schema_parity.py`
fails when the two differ, so the copy cannot drift. The Pydantic content models in `modules/artifacts/domain/content/` mirror
these files and `tests/test_content_models.py` checks that they still describe the same fields — the
models are code, and code is what the checks run against, but a change starts in the schema.

The kinds a run may use, and the schema version of each, are chosen by the workflow definition version of the run, in its `artifact_kinds` and `item_kinds`, see [Workflow definitions](../workflow/README.md). A new kind, or a new version of a schema, becomes available to runs through a new definition version.

| Step | Detail |
|---|---|
| Source | One Pydantic model per kind and version in a backend package `domain/`. The package imports no other backend package |
| Conditional rules | The rules of the table above are functions in the same package, next to the models |
| Used by `modules/workflow/` | The output format an agent must return |
| Used by the artifacts module | Validation of `content` when an artifact or item is saved or edited, and the responses of `GET /api/v1/artifact-kinds` and `GET /api/v1/content-schemas/{kind}/{schema_version}` |
| Used by `research/` | Reading run results in experiments |
| These files | Exported from the models by a script. A check in continuous integration fails when the exported files differ from the committed ones, so a schema change is visible in review |

An agent does not fill every field. Fields marked `readOnly`, and fields marked "Set by the user" in their description, are given a default by the application, and the output format given to the agent leaves them out. The agent also returns the items a new item is linked to, by key, or by `ref` for an item created in the same response, see [Prompts: output models](../architecture/prompts.md#6-output-models); those become trace links and are not part of `content`.

## Changing a schema

A change concerns one kind only. The other kinds keep their version: changing `spec_requirement` adds `spec_requirement.v2.json`, and every other kind stays at version 1. The API version does not change.

1. Add `<kind>.v<n+1>.json` and its model; keep version `n`.
2. Add a function that converts content of version `n` to version `n+1`.
3. New rows are written with the new version. An old row is converted when it is read and saved with the new version when it is next changed.
4. Publish a workflow definition version that uses the new schema version. Runs of earlier definition versions keep the old one.
5. Update the field table in [Data shape](../DATA_SHAPE.md) and the tables above.

A change to `title`, `description` or a display keyword does not change which content is valid, so it is made in the existing file, without a new version.
