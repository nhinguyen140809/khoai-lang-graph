# Evaluation of the workflow

Runs the workflow on a set of written cases, measures the results and says whether a change made them better. Each run goes through the API of the product, in a process of its own, and no person has to answer: the case says what the user sends and decides.

- [What lies where](#what-lies-where)
- [Commands](#commands)
  - [Database and trace viewer](#database-and-trace-viewer)
- [Add or change a case](#add-or-change-a-case)
- [Try a change](#try-a-change)
- [Metrics and thresholds](#metrics-and-thresholds)
- [What is not covered](#what-is-not-covered)

## What lies where

The data is in YAML files, so it changes without any code.

| To change | Edit |
|---|---|
| What the user says, or what the result must hold | `cases/<id>.yaml` |
| Which cases run, how often, with which model and limits | `experiments/<name>/config.yaml` |
| When a difference counts | `thresholds.yaml` |
| What is measured | `METRICS` in `khoailanggraph_evals/metrics.py` |

```text
research/evals/
├── cases/                  one file for each case
├── experiments/<name>/
│   ├── config.yaml         the cases, the repeats, the limits and the variants
│   ├── scores.json         the metrics of every run (committed)
│   ├── summary.md          the same as tables (committed)
│   ├── runs/               the documents and the trace of every run, as JSON and Markdown (not committed)
│   ├── review.md           what a reader found in them (committed)
│   └── results/            the raw results: traces, logs and databases (not committed)
├── thresholds.yaml
├── khoailanggraph_evals/   the code
└── tests/
```

## Commands

From the root of the repository:

| Command | What it does |
|---|---|
| `just eval check` | Checks every data file: a step, a checkpoint, a role or a setting that does not exist is an error |
| `just eval run smoke --fake-models` | Runs with the scripted model of the backend tests: no key, no cost. It shows that a case can run, not how good the result is |
| `just eval run <name> --dry-run` | Lists the runs that are left and the most that they can cost |
| `just eval run <name>` | Does the runs that are left and writes the scores. **It calls the real model and costs money** |
| `just eval run <name> --limit 1` | Does one run, to see what one costs |
| `just eval score <name>` | Scores the recorded runs again, after an expectation or a metric changed |
| `just eval publish <name>` | Writes the documents and the trace of each run to `runs/` as JSON and Markdown, to read and share them |
| `just eval compare <baseline> <candidate> --target <metric>` | Compares two variants and says whether to keep the change. A side is `<name>` or `<name>:<variant>` |

A real run needs `OPENAI_API_KEY`, and `TAVILY_API_KEY` for the web search, in `backend/.env`. It stops before the first call when `backend/.env` changes a value of `backend/config/app.yaml` that the experiment does not name, because the result would then differ from one machine to another.

A run that stopped goes on with the same command. A run without a result is done again. An experiment never mixes runs of different workflow code, cases or configurations: after such a change, make a new folder, or delete the `results/` of the old one. `run` refuses to go on with a recorded run once anything in `backend/` changed. Runs of a later commit may still be added by hand, when that commit changes nothing that the workflow runs, such as a seed script or a lint setting. Say so in the summary and the review.

`results/` exists only on the machine that ran the experiment. It is apart from the database of the app, so a reset of that database does not touch it, but `git clean -x` deletes it. Publish a run and copy `runs/` out of the repository before you clean.

### Database and trace viewer

When `DATABASE_URL` in `backend/.env` names a PostgreSQL server, the runs of an experiment write to one database of that server, named `khoai_eval_` and the experiment folder, made and migrated before the first run. Each run signs up a user of its own, so the runs that go at the same time share no rows, and the database stays after the runs for a look at what they wrote. Otherwise each run keeps a SQLite file in its folder of `results/`.

Each run writes its spans to `trace.jsonl` in its folder. To read them in a trace viewer as well, start MLflow and name it in `EVAL_TRACE_ENDPOINT`, in the environment or in `backend/.env`:

```bash
docker compose -f infra/docker-compose.yml up -d --wait mlflow
EVAL_TRACE_ENDPOINT=http://localhost:5001 just eval run <name>
```

The runner makes an MLflow experiment named after the experiment folder, and every trace of a run carries the tags `eval.experiment`, `eval.variant`, `eval.case` and `eval.repeat`, by which the viewer at http://localhost:5001 filters the runs.

## Add or change a case

Copy a file of `cases/` and give it another name; the name of the file is the `id`. Then run `just eval check`.

```yaml
id: study-rooms
title: Study room booking
sets: [smoke]                     # an experiment names sets or single cases
purpose: Why this case is here.
language: en                      # en or vi, the language of the documents
idea: The first message of the user.

decisions:                        # optional: what the user does at a review
  - checkpoint: checkpoint_spec
    visit: 1                      # the first time that the run stops there
    option: not_ok
    feedback: A loan lasts at most 7 days.
    answers:                      # optional: for the questions of that review
      - question: 'who pays'      # a regular expression on the words of the question
        text: The club.

messages:                         # optional: sent one by one after the run has ended
  - Change the limit to 14 days.

expect:
  - name: the limit is a requirement
    items: [spec_requirement]     # the kinds of item to look in
    matching: ['\b14[ -]days?\b'] # regular expressions; one of them must match
    min: 1                        # how many items must match (1 when left out)
    max: 3                        # no upper limit when left out
    issue: 136                    # the known issue behind a failure, if there is one
  - name: the analysis is written again
    steps: analyst                # counts the steps of a node instead
    run: 2                        # of the second run, which the first message started
```

The run stops only at the checkpoints that the case names. Where the case says nothing, the proposal of the app is taken.

Expect only what the idea, a decision or a message says outright, so that a miss is an error and not a matter of taste. Use patterns for the different ways to write the same thing.

| Set | Cases | For |
|---|---|---|
| `smoke` | 2 short ideas | Does a run still reach its end? |
| `dev` | 6 ideas from different fields, one in Vietnamese | Measuring a change |
| `rework` | 4 projects that the user corrects | Feedback at a review, and messages after the run |

Do not add the scenarios that the report uses for its numbers. Prompts are tuned on these cases, and a number measured on a case that was used for tuning is too good.

## Try a change

1. Change one thing: a prompt, a tool, a model, a limit.
2. If it is configuration, add a variant next to `baseline` in a new experiment:

   ```yaml
   variants:
     baseline: {}
     longer-interviews:
       parameters: { max_turns: 10 }
   ```

   If it is code, copy the `config.yaml` of the baseline to a new folder and run it on the branch of the change.
3. Run it, then compare, for example `just eval compare 2026-12-21-baseline 2027-01-05-new-prompt --target expectations_met`.
4. Run `just eval publish <name>` and read the documents of the runs that missed something, in `runs/<variant>/<case>/r<repeat>.md`, and the steps that led to them in `r<repeat>-trace.md`. Write what you find in `review.md`.
5. Commit `scores.json`, `summary.md` and `review.md`. Share `runs/` with the team outside the repository, because it is large. It holds files of text only: the database and the spans stay in `results/`. The text of the web pages is left out, because it belongs to others and may name private people; its address and the quoted passages stay.
6. When the change is merged, its experiment is the new baseline.

A variant may set `model` (every role), `models` (one role), `parameters` (of a run) and `settings` (a value of `backend/config/app.yaml`, by the name of its environment variable).

## Metrics and thresholds

`summary.md` lists every metric with its meaning. Some say how good the result is, some what the run used, and some only what happened.

The same case gives another result each time, so each case runs three times. `compare` calls a metric better or worse only when the difference is larger than both of these:

- the noise, which is how much the repeats of one case differ, times a factor;
- the smallest change that matters, from `thresholds.yaml`. For cost, time and tokens this is how much more a change may use.

The change is worth keeping when the target metric is better and no other metric is worse. The factor is higher for the other metrics than for the target, because among many metrics one is easily far off by chance.

What a failed run used does not count, since it stopped early; the metric `succeeded` shows the failure.

## What is not covered

- No model judges the text. Whether a requirement is well written, or a persona contradicts itself, has to be read.
- A pattern can miss a correct sentence with other words, or accept a wrong one. Read the document before acting on a miss.
- The web search is live, so the sources differ between runs. This is part of the noise.
- Messages that a user sends while a run still works are not covered.
- One person wrote the expectations. The team should review them.
