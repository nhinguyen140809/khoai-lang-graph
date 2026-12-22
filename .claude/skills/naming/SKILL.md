---
name: naming
description: How to choose and review a name of any kind - variable, parameter, field, function, method, type, class, module, file, key, constant, setting, route, event, branch. Use before naming or renaming anything in code, while writing code, and when reviewing a diff for unclear names: vague words, two-word names that say nothing, one concept under two words, one word with two meanings, names that leak another feature.
---

# Naming

A name is the only documentation that every reader sees, at every place the thing is used. A name
is good when a reader who sees it alone, at a call site in another module, can tell what it is
without opening its definition.

## The four faults to avoid

These are the faults found most often in names written by an agent; check every new name for each:

1. **Vague or generic word.** `data`, `info`, `parts`, `answer`, `result`, `manager`, `handle`. The
   word is true of almost anything, so it says nothing (see the table below).
2. **A short name that is not specific.** Two words such as `run_parts`, `walk_parts`,
   `answer_context`, `process_item` read well but leave open of what, whose, for what. A name holds
   every concept that a reader needs to tell it apart from its neighbours (see "Build the name").
3. **One concept, two words.** `answer` in one module and `reply` in another for the same act;
   `fetch`, `get`, `load` for the same kind of read. A reader assumes two words mean two things.
4. **One word, two meanings.** `answer` for the reply of the assistant, the answer to a review
   question and an HTTP response; `turn` for a turn of an interview and a row lock. A reader
   carries the first meaning into the second place.

## Build the name

Naming is a design step, done in three moves (Feitelson et al.: developers who follow them choose
names with more of the needed concepts, and judges prefer those names two to one):

1. **Select the concepts.** Ask of the value: what kind of thing is it, of what or of whom, for
   what role, in which state or unit. Write them down: "the reply / of the assistant / to a message
   / as a job of the worker".
2. **Choose one word per concept**, the word the codebase and the field already use for it: the
   established technical term (from official docs) or the domain term of the bounded context. Grep
   the codebase for the word and for its synonyms before choosing.
3. **Construct the name** from those words, in the naming convention of the language, dropping only
   the concepts that the place already states (the class, the module, the type of a parameter).

Then test it:

- **Call-site test.** Read the name where it is used, far from its definition: `job.dependencies`,
  `served_models(request)`. If the reader must open the definition, a concept is missing.
- **"Of what?" test.** For a noun, ask "of what, whose?"; for a verb, ask "to what, with what
  result?". `answer` fails (whose answer, to what?); `assistant_reply` and `interrupt_answer` pass.
- **Two-meanings test.** Grep the word. If it already names another concept in the same bounded
  context, choose another word.
- **Honest test.** The name says everything the thing does and nothing it does not (see "Name and
  behavior agree"). A name that cannot be honest without "and" names something that does two jobs:
  split it.

Length follows scope: a loop index or a three-line local may be short, a module-level, public or
cross-module name holds all its concepts. Asking only for "longer names" does not help; asking for
the missing concepts does.

## Vague words

These words are true of almost any value, so they are never a name or the main word of one:

| Vague word | Name instead |
| --- | --- |
| `data`, `info`, `details`, `object`, `item` (when the domain has no item), `stuff`, `thing` | what it holds: `profile`, `usage`, `payload`, the domain noun |
| `part`, `parts`, `piece`, `bits` | the role of the values: `dependencies`, `state`, `settings`, `sections` |
| `manager`, `helper`, `util`, `utils`, `misc`, `common`, `service` (as the whole name) | a noun phrase of the one responsibility: `RateLimiter`, `PathBuilder`, `InvoiceCalculator` |
| `handle`, `process`, `do`, `manage`, `run` (as the verb of a function) | what it does: `validate`, `enqueue`, `render`, `charge` |
| `get` for a call that computes, loads or has effects | `calculate`, `load`, `fetch`, `find`, `build` |
| `result`, `response`, `answer`, `output`, `value` (when the place has several) | what the result is: `created_project`, `assistant_reply`, `interrupt_answer` |
| `new`, `old`, `tmp`, `2`, `final` as a suffix | what makes the two differ: `draft_project`, `saved_project` |
| `share` | `ratio` (0 to 1) or `percent` (0 to 100); see "Names of quantities" |
| `user`, `customer` (when the domain has a more exact role) | the role: `reviewer`, `owner`, `shopper` |

`process` the noun (an OS process), `handler` for the handler of one kind of event or job, and
`service` inside a longer name (`ExportService`) keep their technical meaning.

## Names of quantities

The name tells which kind of quantity a number is, with the term that technical docs use:

| Term | Meaning | Example |
| --- | --- | --- |
| `ratio` | part of a whole, 0 to 1 (strictly, any quotient of two amounts) | `disk_usage_ratio`, `min_cleanable_ratio` |
| `percent` | the same, 0 to 100 | `cpu_percent` |
| `rate` | amount per unit of time; also an established pair such as `error_rate` | `requests_per_minute` |
| `utilization` | used part of a limit, 0 to 1, in metrics | `memory.utilization` |
| `limit`, `max_*` | the most that is allowed | `max_attempts` |
| `quota` | what one caller may use in a period | `daily_quota` |
| `threshold` | the value at which behavior changes | `score_threshold` |
| `weight` | relative importance; weights need not add up to 1 | `title_weight` |
| `margin` | spare amount kept before a limit | `join_margin` |

- `ratio` is the default for 0 to 1: Prometheus uses it as the suffix and Kafka in its settings.
  `fraction` is also established (Spark `memory.fraction`); follow the stack when it has a habit.
- Say of what: `academic_ratio` inside the group `time_budget`, or `academic_time_ratio` alone.
- Not `share`: these docs do not use it for such a value, it reads as finance, and it is also a verb.

## One word per meaning

- In one bounded context a word names one concept, and a concept has one word: in names,
  parameters, comments, docstrings and docs alike (Clean Code: "pick one word per concept" and
  "don't pun").
- When a word has come to mean two things, give each meaning its own established word, rename every
  use (identifiers, parameters, prose), and write the list in the naming section of the project's
  contributing guide: meaning, word, examples.
- A name that is part of a contract (a database table, a stored value, an environment variable, an
  error code, a field of a public API or of a model output schema) keeps its word until a change of
  its own migrates it. Say so in the list.

## Names stay in their bounded context

- A module names its concepts with the words of its own context (the ubiquitous language of DDD is
  ubiquitous within a bounded context, not across the system). The same word may mean another thing
  in another context; that is a boundary, not a pun.
- Its names, parameters and types do not name the concepts of another feature, nor the caller that
  uses them ("for the dashboard", "frontend_*").
- The parameters of a function belong together and to its one responsibility. A function takes the
  values of its own context, not an object of another feature to read one field of it; a long list
  of unrelated parameters means it does several things.
- The same holds for every kind of name: modules, files, classes, functions, fields, keys,
  constants, settings and events.

## Name and behavior agree

The linguistic antipatterns of Arnaoudova et al. are names that promise one thing while the code
does another. Check each new function and field:

- `get_*` returns a stored value and has no effect; a call that computes, queries or writes is named
  for that.
- `is_*`, `has_*`, `can_*`, `should_*` return a boolean, and nothing else.
- `set_*` changes the value and returns nothing.
- A singular name holds one value; a plural or collection name (`runs`, `run_ids`) holds many, and a
  name for many does not hold one.
- A name that says a condition (`*_if_*`, `ensure_*`, `*_or_404`) checks it.
- The type, the unit and the comment agree with the name: `timeout_seconds` is in seconds.

## Naming smells

From Hilton's "naming smells", each fixed by a rename:

- Meaningless names: `foo`, `x`, `thing`.
- Abstract names: `data`, `object`, `value`.
- Numeric suffixes: `employee2`; name the difference instead.
- Abbreviations: `acc`, `pos`, `mod`, `auth`; write the word (well known ones such as `id`, `url`,
  `http` stay).
- Single letters outside a tiny scope.
- Type encoded in the name: `str_name`, `user_list`, `appointment_list`; use the domain word
  (`calendar`) or the plain plural.
- Wrong names: the right word for the wrong thing (`order` for what is a `shipment`).

## Before finishing

1. List every name the diff adds or renames: `git diff -U0 | grep '^+'` and read the identifiers,
   including parameters, fields, keys, files and test names.
2. For each, run the call-site, "of what?", two-meanings and honest tests above.
3. Grep each main word of a new name in the codebase: does it already mean something else, or does
   another word already mean this?
4. Rename what fails, everywhere: definitions, uses, parameters, docstrings, comments and docs.
5. Report the names that keep an old word because they are part of a contract.

## Sources

- Feitelson et al., "How Developers Choose Names", IEEE TSE (arXiv 2103.07487): the three-step
  model; names built with it hold more concepts and are preferred. Alpern et al. 2024 (arXiv
  2402.10022) reproduce it.
- Robert C. Martin, Clean Code, chapter 2 "Meaningful Names": one word per concept, don't pun.
- Arnaoudova et al., "Linguistic antipatterns" (CSMR 2013; Empirical Software Engineering 2016):
  names that disagree with behavior.
- Peter Hilton, "Naming smells" (hilton.org.uk/blog/naming-smells) and "Domain-specific weasel
  words" (hilton.org.uk/blog/weasel-words); Hilton and Hermans, "Naming guidelines for professional
  programmers" (PPIG 2017).
- Eric Evans, Domain-Driven Design: ubiquitous language within a bounded context.
- Arlo Belshee, "Good naming is a process, not a single step": improve a name each time you learn
  more about the thing.
