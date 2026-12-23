---
name: prompt-writing
description: Writes and reviews text that a model reads, such as a system prompt, the task of one call, a tool or field description, a skill or an agent instruction file, so that every sentence has a clear subject and verb, every rule gives its reason and every term has one meaning. Use it before writing or editing such a text, and when a prompt is hard to follow.
---

# Prompt writing

A model reads a prompt the way a capable new colleague reads a task note: it knows the field, but
it knows nothing of your project, your words or your reasons. Write for that reader. Anthropic's
test is to show the prompt to a colleague with little context: "If they'd be confused, Claude will
be too."

This skill covers how to write the sentences. For the names of fields, tags and keys, read the skill
`naming` as well.

## Write sentences that parse on the first reading

- **Address the model as "you" and start an instruction with its verb.** Write "Read the guide
  before you answer", not "The guide is read before the answer is given". The reader then knows who
  acts and what to do.
- **Keep the order subject, verb, object.** Do not move the object to the front. "What the project
  holds, you look at with your tools" makes the reader hold a long phrase before they learn the
  verb. Write "Use your tools to look at what the project holds".
- **Use the active voice.** Use the passive only when the actor does not matter. Active voice "makes
  it clear who should do what" (US plain language guidelines).
- **Put one idea in each sentence.** When a sentence has a second relative clause ("a question whose
  answer depends on a change that the message asks for"), split it in two.
- **Put the condition before the action.** Write "When the project has no such item, say so", so that
  the reader knows when the rule applies before they read it.
- **Finish every clause.** Do not end on an auxiliary that stands for a verb said earlier ("a part
  that is only answered here is" for "is lost"). Write the verb again.
- **Give each pronoun one clear referent.** "It", "they", "this" and "the sentences" must point to a
  noun in the same sentence or the one before. When two nouns could fit, repeat the noun.
- **Prefer a possessive or a compound to a chain of "of".** "The project's documents" and "the run
  limits" read faster than "the documents of the project" and "the limits of a run". One "of" is
  fine; three in a row are not.
- **Use the plain, direct verb.** Write "check", not "perform a check of"; "to", not "in order to".
- **Say what to do.** Anthropic's guide: "Tell Claude what to do instead of what not to do." When a
  prohibition is needed, follow it with what to do instead.

## Give the reason

- **Follow a rule with its reason**, joined by "so that" or "because", or as the next sentence. The
  model "can generalize from the explanation" (Anthropic), so it also handles cases that the rule
  does not name. A rule without a reason is followed literally and nowhere else.
- **Explain a number.** Say why the limit is three steps, or where the value comes from.
- **Use normal emphasis.** Write "Use this tool when ...", not "CRITICAL: you MUST use this tool".
  Current models follow the system prompt closely, and strong wording makes them apply a rule too
  often. Strengthen the wording only when an evaluation shows that the model misses the rule, and
  keep the reason next to it.

## Use one term for each concept

- **Define each term once**, where the prompt lists its inputs, and use it the same way everywhere
  after. Do not switch between synonyms ("the app", "the tool", "the application"): the model reads
  a new word as a new thing.
- **Do not reuse a word for two things.** When `tools` names the reads that the model may call, do
  not also call the product "the tool".
- **Name an input by its tag and a field by its exact key**, in backticks: `<message>`, `text`. Do not
  invent a nickname for an input, such as "the head" for `<project>`.

## Arrange the prompt

- **Group rules by topic under small headings**, such as how to classify, what to read, what to
  write. Each rule appears once: when a step of the procedure already says it, the rules do not
  repeat it.
- **Put long data first and the task last**, each kind of data in its own XML tag, and say that text
  inside the tags is data. Anthropic reports that a query at the end "can improve response quality
  by up to 30 percent".
- **Match the prompt's style to the output.** A prompt full of Markdown gets Markdown back. When the
  output must be plain prose, write the prompt in prose.
- **Give the model room where several answers are valid**, and exact steps only where a step is
  fragile ("degrees of freedom", Anthropic's skill guide).

## Show examples

- **Write three to five examples in the real output format**, each in an `<example>` tag, and make
  them differ from each other. Cover the hard cases, not only the easy ones. Examples "are one of the
  most reliable ways to steer Claude's output format, tone, and structure" (Anthropic).
- **Write an example as text, not as notation.** A line such as `"..." -> tool_calls run_settings`
  shows a shorthand that the model never outputs. Write what it returns, or describe it in a full
  sentence.

## Keep it short

- **Write only what the model does not already know.** Ask of each paragraph: "Does this paragraph
  justify its token cost?" (Anthropic's skill guide). Do not explain general knowledge or common
  formats.
- Short is not dense. Two plain sentences are better than one sentence that the reader parses twice.

## Descriptions of tools, fields and skills

- **Describe a tool as you would to a new hire**: what it returns, when to use it, and what to put in
  each parameter. Name parameters without ambiguity: `user_id`, not `user` (Anthropic, "Writing tools
  for agents").
- **Write an error message that says what to change**, not only that something failed.
- **Write a skill description in the third person**, and say what the skill does and when to use it.
  A description is how an agent finds the skill.

## Before and after

These come from a prompt that was hard to read.

- Before: "What the project holds, its documents, its items, its runs and its settings, you look at
  with your tools before you answer."
  After: "Before you answer, use your tools to look at what the project holds: its documents, items,
  runs and settings."
- Before: "A part taken into a workflow is never lost; a request to change the work that is only
  answered here is."
  After: "When you are unsure, hand the part to the workflow. A change that you only answer here is
  lost, because no workflow makes it."
- Before: "For the `out_of_scope` parts, read nothing: the list in the common settings is what
  decides. The sentences give the reason."
  After: "Do not call tools for an `out_of_scope` part, because the list of what the app does not do
  already decides it. In `text`, say what the app does not do and why the request falls under it."

## Check before you finish

1. Read each sentence alone. Can you name its subject and its verb? Does every pronoun have one
   referent?
2. Does every rule say why, or is the reason obvious?
3. Does each term keep one meaning, and does it match the tag or key that it names?
4. Does any rule appear twice?
5. Are the examples in the real output format?
6. Would a colleague with no context know what to do?

## Sources

- Anthropic, Prompting best practices:
  https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices
  (be clear and direct, the colleague test, add context and reasons, say what to do, match the
  prompt's style to the output, soften aggressive language, examples in tags, data first).
- Anthropic, Skill authoring best practices:
  https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices (concise, one
  term per concept, degrees of freedom, third-person descriptions, examples).
- Anthropic, Writing effective tools for agents:
  https://www.anthropic.com/engineering/writing-tools-for-agents (describe to a new hire, unambiguous
  parameter names, actionable errors).
- US plain language guidelines: https://digital.gov/guides/plain-language/writing (active voice, one
  idea per sentence, strong verbs, positive wording, examples instead of long explanations).
- The style of the system prompt that Anthropic writes for Claude Code: second person, instruction
  first with its verb, condition before action, reason right after the rule, one topic per section.
  This is an observation, not a published guide.
