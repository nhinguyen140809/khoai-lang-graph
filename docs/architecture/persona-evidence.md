# Persona evidence

How the interviewees are built from real documents, and which checks keep their evidence true.

The workflow does not invent its interviewees from the product idea alone. It finds documents in which real people speak, notes what each group cares about with the exact words, and builds every persona from those notes. A reader can follow a persona back to the sentence and the document it comes from.

The kinds and links named here are defined in [Data shape](../DATA_SHAPE.md), the order of the steps in [Agent workflow](README.md#5-agent-workflow).

## Where the idea comes from

The steps adapt the way MAJ-EVAL creates personas ([Multi-Agent-as-Judge, arXiv:2507.21028](https://arxiv.org/abs/2507.21028)). The paper reads domain documents, finds the stakeholders in them with the dimensions they judge by, and turns each into an agent that evaluates a text. Here the personas are interviewed for requirements instead; the debate between the judges in the paper is not used.

| Idea of the paper | In the workflow |
|---|---|
| Find the stakeholders of a document and what they judge by | `stakeholder_miner`: one model call for each document, one `stakeholder_observation` for each group and dimension |
| Join similar stakeholders, keep distinct dimensions | `persona_generator`: the groups are stored in `stakeholder_groups` of the `persona_catalog` |
| Make one persona for each joined dimension | `persona_generator`: each `persona` has one `evaluative_dimension` and the evidence for it |

## From a document to a persona

| Step | Reads | Writes |
|---|---|---|
| `corpus_builder` | The plan, the uploaded documents, the pages it finds | `research_corpus` with `source_document` items |
| `stakeholder_miner` | One document at a time | `stakeholder_observation` items, each linked `evidenced_by` to its document |
| `persona_generator` | The observations, not the documents | `persona_catalog` with `persona` items, each linked `grounded_in` to its observations |

The trace of a persona is therefore `persona` - `grounded_in` -> `stakeholder_observation` - `evidenced_by` -> `source_document`.

## Checks in code

The prompts ask for exact quotes, and the code checks them, so a wrong quote is not stored.

| Check | When it fails |
|---|---|
| A chosen document is one of the uploads or of the pages that the search returned | The step fails |
| The quote of an observation is in its document, word for word | The observation is left out. A quote that differs only in case is written as the document has it |
| An observation names the document it was read from | The observation is left out |
| A persona cites observations that exist | The unknown ones are left out; a persona with no evidence left is not stored |
| The quote and the document that a persona cites are those of the observation | The step fails |
| The type of a persona is one of the stakeholder types of the plan | The persona is not stored |

When no observation passes, the miner keeps one sentence of each document as context, copied word for word, so that the run can go on. These observations have the stakeholder name `Document`.

## Limits

- The evidence shows that a sentence is in a document. It does not show that the document is right or that it speaks for the whole group.
- Types of stakeholders without evidence are listed in `uncovered_stakeholder_types` of the catalog.
- A persona is a simulation. What it says in an interview is an answer of the model, not a quote of a person.
