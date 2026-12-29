# 2026-12-28-create-agent-loops

- Runs: 24, of 10 cases
- Code: commit `0e5a3a9c2`, kept by the tag `eval/2026-12-28-create-agent-loops`.

This page is written by `score`; do not edit it.

## Metrics

The mean over the cases, +/- the standard deviation between the repeats of one case.

| Metric | baseline | Reading | Meaning |
| --- | --- | --- | --- |
| `succeeded` | 0.95 +/- 0.236 | higher is better | 1 when every run of the case succeeded, else 0 |
| `expectations_met` | 0.843 +/- 0.077 | higher is better | ratio of the expectations of the case that hold |
| `personas_grounded` | 1 +/- 0 | higher is better | ratio of the interviewees that rest on an observation from a document |
| `requirements_sourced` | 1 +/- 0 | higher is better | ratio of the requirements of the specification that are based on the analysis |
| `needs_quoted` | 1 +/- 0 | higher is better | ratio of the raw requirements that quote an interview |
| `requirements_in_backlog` | 1 +/- 0 | higher is better | ratio of the requirements of the specification that a backlog item covers |
| `repeated_questions` | 0 +/- 0 | lower is better | ratio of the interview questions that repeat an earlier one to the same interviewee |
| `answer_problems` | 0 +/- 0 | lower is better | values of the answers of the models that broke a rule |
| `failed_model_calls` | 0 +/- 0 | lower is better | ratio of the model calls that ended with an error |
| `failed_tool_calls` | 0.000343 +/- 8.59e-05 | lower is better | ratio of the tool calls that ended with an error |
| `cost_usd` | 1.56 +/- 0.261 | resource | cost of the model calls |
| `duration_s` | 1,750 +/- 359 | resource | seconds from the idea to the end |
| `input_tokens` | 3,810,725 +/- 724,444 | resource | tokens sent to the models |
| `output_tokens` | 344,793 +/- 43,500 | resource | tokens written by the models |
| `cache_read` | 0 +/- 0 | information | ratio of the input tokens read from the cache |
| `model_calls` | 237 +/- 39.6 | information | calls to a model |
| `tool_calls` | 293 +/- 37.2 | information | calls of a tool |
| `steps` | 61.2 +/- 7.52 | information | steps of the workflow |
| `open_problems` | 8.38 +/- 3.69 | information | open issues, conflicts and ambiguities |
| `personas` | 3.2 +/- 0.471 | information | interviewees |
| `requirements` | 27.2 +/- 4.22 | information | requirements of the specification |
| `backlog_items` | 32.5 +/- 5.96 | information | epics and user stories |

## Missed expectations

The number of runs that missed each one.

| Case | Expectation | baseline |
| --- | --- | --- |
| building-maintenance | the alarm within five minutes is a requirement | 2 of 2 |
| building-maintenance | the phone number stays hidden from contractors | 1 of 2 |
| food-bank | the budget is respected as a constraint | 1 of 3 |
| sports-club-interviewee | the caretaker is interviewed | 1 of 2 |
| sports-club-interviewee | the limit of 20 people is still a requirement | 1 of 2 |
| sports-club-interviewee | the message leads to an interview | 1 of 2 |
| sports-club-interviewee | the research is not done again | 2 of 2 |
| translation-desk | the answer within four hours is a requirement | 1 of 3 |
| translation-desk | the check by a second person is a requirement | 2 of 3 |
| translation-desk | the deletion after 90 days is a requirement | 2 of 3 |
| translation-desk | the deletion after 90 days reaches the backlog | 2 of 3 |
| translation-desk | the quote within an hour is a requirement | 2 of 3 |
| vet-clinic | records are kept for ten years | 3 of 3 |

## Failed runs

| Variant | Case | Repeat | Error |
| --- | --- | --- | --- |
| baseline | sports-club-interviewee | 3 | `cost_limit_exceeded` |
