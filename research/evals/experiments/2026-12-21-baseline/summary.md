# 2026-12-21-baseline

- Runs: 30, of 10 cases
- Code: commit `0e4b07c1e`, kept by the tag `eval/2026-12-21-baseline`.

This page is written by `score`; do not edit it.

## Metrics

The mean over the cases, +/- the standard deviation between the repeats of one case.

| Metric | baseline | Reading | Meaning |
| --- | --- | --- | --- |
| `succeeded` | 0.733 +/- 0.365 | higher is better | 1 when every run of the case succeeded, else 0 |
| `expectations_met` | 0.754 +/- 0.143 | higher is better | ratio of the expectations of the case that hold |
| `personas_grounded` | 0.956 +/- 0.192 | higher is better | ratio of the interviewees that rest on an observation from a document |
| `requirements_sourced` | 0.338 +/- 0.45 | higher is better | ratio of the requirements of the specification that are based on the analysis |
| `needs_quoted` | 0.743 +/- 0.418 | higher is better | ratio of the raw requirements that quote an interview |
| `requirements_in_backlog` | 0.951 +/- 0.166 | higher is better | ratio of the requirements of the specification that a backlog item covers |
| `repeated_questions` | 0.00327 +/- 0.00918 | lower is better | ratio of the interview questions that repeat an earlier one to the same interviewee |
| `answer_problems` | 10.4 +/- 10.4 | lower is better | values of the answers of the models that broke a rule |
| `failed_model_calls` | 0.0101 +/- 0.0116 | lower is better | ratio of the model calls that ended with an error |
| `failed_tool_calls` | 0 +/- 0 | lower is better | ratio of the tool calls that ended with an error |
| `cost_usd` | 0.542 +/- 0.0488 | resource | cost of the model calls |
| `duration_s` | 1,274 +/- 251 | resource | seconds from the idea to the end |
| `input_tokens` | 567,562 +/- 56,627 | resource | tokens sent to the models |
| `output_tokens` | 310,146 +/- 37,016 | resource | tokens written by the models |
| `cache_read` | 0 +/- 0 | information | ratio of the input tokens read from the cache |
| `model_calls` | 80.6 +/- 8.89 | information | calls to a model |
| `tool_calls` | 12.4 +/- 0.183 | information | calls of a tool |
| `steps` | 63.1 +/- 8.04 | information | steps of the workflow |
| `open_problems` | 14.6 +/- 7.18 | information | open issues, conflicts and ambiguities |
| `personas` | 3.17 +/- 0.183 | information | interviewees |
| `requirements` | 26.5 +/- 8.27 | information | requirements of the specification |
| `backlog_items` | 31.6 +/- 12 | information | epics and user stories |

## Missed expectations

The number of runs that missed each one.

| Case | Expectation | baseline |
| --- | --- | --- |
| building-maintenance | the alarm within five minutes is a requirement | 3 of 3 |
| building-maintenance | the phone number stays hidden from contractors | 1 of 3 |
| food-bank | counting without a connection is a requirement | 1 of 3 |
| food-bank | the budget is respected as a constraint | 1 of 3 |
| food-bank | the expiry of food is a requirement | 1 of 3 |
| fruit-cooperative | thời hạn trả tiền là một yêu cầu | 3 of 3 |
| museum-guide | the people of the museum are interviewed | 1 of 3 |
| sports-club-interviewee | the caretaker is interviewed | 1 of 3 |
| sports-club-interviewee | the message leads to an interview | 1 of 3 |
| sports-club-interviewee | the research is not done again | 3 of 3 |
| translation-desk | the answer within four hours is a requirement | 3 of 3 |
| translation-desk | the check by a second person is a requirement | 1 of 3 |
| translation-desk | the deletion after 90 days is a requirement | 3 of 3 |
| translation-desk | the deletion after 90 days reaches the backlog | 3 of 3 |
| translation-desk | the quote within an hour is a requirement | 2 of 3 |
| vet-clinic | records are kept for ten years | 3 of 3 |
| vet-clinic | the reminder is a requirement | 1 of 3 |
| workshop-new-limit | the new limit is a requirement | 1 of 3 |
| workshop-new-limit | the old limit is gone | 3 of 3 |

## Failed runs

| Variant | Case | Repeat | Error |
| --- | --- | --- | --- |
| baseline | bakery-interview-again | 2 | `node_failed` |
| baseline | bakery-interview-again | 3 | `node_failed` |
| baseline | building-maintenance | 2 | `node_failed` |
| baseline | sports-club-interviewee | 3 | `node_failed` |
| baseline | translation-desk | 1 | `node_failed` |
| baseline | translation-desk | 2 | `node_failed` |
| baseline | translation-desk | 3 | `node_failed` |
| baseline | workshop-new-limit | 2 | `node_failed` |
