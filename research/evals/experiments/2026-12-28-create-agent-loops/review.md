# Review of 2026-12-28-create-agent-loops

- **Reader:** an AI assistant, on 2026-12-29. The team should re-read a part of the runs and correct the scores below.
- **Compared with:** [2026-12-21-baseline](../2026-12-21-baseline/review.md). The question in `config.yaml` names a run of 2026-12-27; that run is not kept in the repository, so this review compares with the baseline instead.
- **Runs:** 29 of the 30 planned runs are scored.
  - 6 runs failed at the start because the key of the web search had expired. 5 of them were run again on 2026-12-29 and are scored here: building-maintenance repeat 2, ferry-personas repeat 1, fruit-cooperative repeat 2, sports-club-interviewee repeat 1 and workshop-new-limit repeat 1. They ran on commit `db8741224`. Its workflow code and prompts are the same as `0e5a3a9c2`. Only the demo seed script, a lint whitelist, where a dependency is declared and the mocks of the web app differ. Section 5 says what those 5 runs showed.
  - The 6th run that failed at the start, workshop-new-limit repeat 3, was not run again.
  - sports-club-interviewee repeat 3 stopped at the cost limit (section 1).
- **Scope:**
  - Every run was read in a digest: the idea, the personas, the coverage of each interview, the titles of all requirements and stories, and the issues of the validator.
  - The full text was read for food-bank, building-maintenance, vet-clinic, sports-club-interviewee and workshop-new-limit, and the trace for every missed expectation.
- **Limit:** one reader. The scores show where to look. They are not a measurement.

## 1. Numbers against the baseline

From `just eval compare 2026-12-21-baseline 2026-12-28-create-agent-loops --target expectations_met`, on the 9 cases whose input did not change. bakery-interview-again is left out, because its input changed after the baseline.

| Metric | Baseline | This run | Verdict of `compare` |
| --- | --- | --- | --- |
| `succeeded` | 0.778 | 0.963 | no clear change |
| `expectations_met` | 0.766 | 0.841 | no clear change |
| `requirements_sourced` | 0.355 | 1 | better |
| `needs_quoted` | 0.752 | 1 | better |
| `answer_problems` | 10.4 | 0 | better |
| `cost_usd` | 0.53 | 1.54 | worse |
| `duration_s` | 1,254 | 1,577 | no clear change |
| `input_tokens` | 550,021 | 3,787,484 | worse |
| `model_calls` | 77.6 | 232 | information |
| `tool_calls` | 12.5 | 289 | information |

By case, the mean of `expectations_met` and of `cost_usd`:

| Case | Expectations met | Cost (USD) | Failed runs |
| --- | --- | --- | --- |
| bakery-interview-again | 1.0 -> 1.0 | 0.64 -> 1.67 | 2 of 3 -> 0 of 3 |
| building-maintenance | 0.73 -> 0.80 | 0.46 -> 1.27 | 1 of 3 -> 0 of 3 |
| ferry-personas | 1.0 -> 1.0 | 0.47 -> 1.36 | 0 of 3 -> 0 of 3 |
| food-bank | 0.80 -> 0.93 | 0.39 -> 1.14 | 0 of 3 -> 0 of 3 |
| fruit-cooperative | 0.80 -> 0.93 | 0.61 -> 1.72 | 0 of 3 -> 0 of 3 |
| museum-guide | 0.92 -> 1.0 | 0.41 -> 1.16 | 0 of 3 -> 0 of 3 |
| sports-club-interviewee | 0.80 -> 0.60 | 0.82 -> 2.29 | 1 of 3 -> 1 of 3 |
| translation-desk | 0.33 -> 0.50 | - -> 1.22 | 3 of 3 -> 0 of 3 |
| vet-clinic | 0.73 -> 0.80 | 0.48 -> 1.30 | 0 of 3 -> 0 of 3 |
| workshop-new-limit | 0.78 -> 1.0 | 0.60 -> 2.41 | 1 of 3 -> 0 of 2 |

In short:
- The failures of the baseline are gone: no output is refused, and no node fails on a value outside its list.
- Every requirement now rests on the analysis, and every need quotes an interview.
- A run costs about 2.9 times as much and takes 26 percent longer. A run makes 3 times as many model calls, and no input token is read from the cache.
- `expectations_met` rises by 0.075, which is below the noise limit of 0.078, so `compare` does not call it better. One case falls: sports-club-interviewee.

The only failed run, sports-club-interviewee repeat 3, stopped at 3.02 USD in the validator of the second run:
- The router sent the message about the caretaker back to the planner, so the plan, the corpus, the personas and two new interviews were made again.
- The analysis, the specification and the backlog were then written again. The second pass of the backlog manager alone made 50 model calls for 0.45 USD.

## 2. Findings across the cases

Ordered from the largest effect to the smallest.

1. **What the idea states, and no interviewee says, is still lost.** A requirement must now rest on the analysis, and the analysis rests on the interviews. A number that only the idea gives has no way in.
   - vet-clinic: records kept for ten years are missing in 3 of 3 runs. Nothing says that payment stays at the front desk either.
   - translation-desk: the check by a second person and the deletion after 90 days are missing in 2 of 3 runs. In repeat 2, the only retention rule is a record kept "for up to three years".
   - building-maintenance: the alarm within five minutes is missing in 2 of 2 runs. Repeat 1 writes a limit of one minute (REQ-043), which nobody stated.
   - The baseline review named the fix: a requirement may cite the idea as its source (#134). It is not done yet.
2. **A message about a new interviewee does not reach the persona generator.** This is sports-club-interviewee, which falls from 0.80 to 0.60.
   - The router sends the message to the corpus builder, with the instruction to find documents in the voice of a caretaker.
   - The corpus builder finds only hall rules and job adverts. Its 16 searches run out, and it keeps nothing.
   - The persona generator runs next without the directive, reads "change only what the directive asks", and writes no persona. It reports that "the user has asked for no change".
   - The user said who the caretaker is and what he does. That statement is not counted as evidence, because a persona must rest on a document.
   - The router does not route the same message the same way each time: in repeat 3 it sent the message to the planner, and the run hit the cost limit (section 1).
3. **An interview still covers few of the points of its plan.** The plans list 30 to 40 points for each interviewee. Six turns cover 5 to 8 of them, and every interview stops at `max_turns`. The points late in the plan are never asked: in food-bank repeat 1, the last five points of the coordinator, about money, free tools and where data is kept, are all uncovered, and the budget is missed as a constraint in 1 of 3 runs.
4. **Cost goes to the agents that read and write the items.** Over the 29 runs of this experiment and its retry, the validator takes 27 percent of the cost, the analyst 21, the backlog manager 16 and the requirement engineer 14.
   - The validator makes 24 model calls a step, up to 47.
   - The reads are batched: most calls of `entries_read` fetch 5 to 10 items. The calls are many because the work is done in many turns, each of which sends the whole history again.
   - No input token is read from the cache (`cache_read` is 0), so each of these turns pays its full input.
5. **A rework rarely copies a requirement now.** In the baseline, a rework added requirements next to the old ones in 4 cases. Here 27 of 29 runs have no two current requirements with the same title.
   - building-maintenance repeat 1 has 6 extra copies after the second check: "The manager learns the work is done from the invoice" is current 3 times (REQ-035, REQ-041, REQ-045).
   - ferry-personas repeat 3 has one: "Season ticket covers the car without booking".
6. **Open questions are written into acceptance criteria.** For example, vet-clinic REQ-017 ends with "which blood results count ... is still to be decided by the clinic". The validator reports this in building-maintenance (VAL-019, six requirements), but the requirements stay as they are.
7. **Some requirements name a simulated person.** Over this experiment and its retry, 3 of 772 current requirements do, all in vet-clinic: "Dr. Anneke's consultation bookings", "Dr. Anneke's procedure block" and "a same-day visit with Dr. Anneke". A requirement should name the role, a vet who operates.
8. **Rules that nobody stated still appear, less often.** Examples: ferry-personas REQ-015, a deposit between 25 percent and the full fare, and the one-minute alarm of finding 1. Most rules now come from an interview answer, and the rationale says which one.

## 3. Scores by case

The rubric is the one of the baseline review, for the criteria that this reading can support. Each score is from 1 to 5.

### Package

| Case | Coverage | Stakeholders | Consistency | Usefulness |
| --- | --- | --- | --- | --- |
| food-bank | 4 | 5 | 4 | 4 |
| building-maintenance | 3 | 4 | 2 | 3 |
| translation-desk | 2 | 3 | 4 | 2 |
| vet-clinic | 3 | 3 | 4 | 3 |
| museum-guide | 4 | 4 | 4 | 4 |
| fruit-cooperative | 5 | 4 | 4 | 4 |
| ferry-personas | 4 | 4 | 4 | 4 |
| bakery-interview-again | 5 | 4 | 5 | 4 |
| workshop-new-limit | 4 | 4 | 4 | 4 |
| sports-club-interviewee | 3 | 3 | 3 | 3 |
| Mean | 3.7 | 3.8 | 3.8 | 3.5 |
| Mean of the baseline | 2.4 | 2.8 | 2.6 | 2.3 |

- Coverage rises the most. bakery-interview-again keeps the answers of the user (orders until 18:00, payment in the shop), fruit-cooperative keeps the payment within three days and the weak signal, and workshop-new-limit replaces the limit of seven days with fourteen.
- Consistency rises because a rework now supersedes the old requirement instead of adding one next to it (finding 5). building-maintenance repeat 1 is the exception.
- translation-desk stays the weakest. Repeat 1 interviews a freelancer, a reviser and a client, but nobody at the desk or for data protection. Its specification is about the revision of a text, and the quote within an hour and the deletion after 90 days are missing.

### Requirements and user stories

About 30 requirements and 20 stories of food-bank, vet-clinic, building-maintenance and workshop-new-limit were read in full.

| Criterion | Score | Reason |
| --- | --- | --- |
| Necessary | 4 | Most are needed. Few rules come from nowhere (finding 8). |
| Unambiguous | 4 | Precise terms, with ambiguities raised as their own items. Some open questions sit in acceptance criteria (finding 6). |
| Verifiable | 4 | Each has acceptance criteria and a verification method. |
| Correct | 3 | Constraints of the idea are missing or changed (finding 1). |
| Story quality | 5 | Each story has a role, a goal, a benefit, points and Given, When, Then criteria that match its requirement. |

### Personas and interviews

| Criterion | Score | Reason |
| --- | --- | --- |
| Realism | 5 | Named people with a role, a day and their own words. |
| Distinctness | 4 | Three different types in most runs. Some types that the idea names are missing, for example the desk of translation-desk and the caretaker (finding 2). |
| Question quality | 5 | Questions about the last time something happened, with follow-ups on the answer before. |
| Coverage of the plan | 2 | 5 to 8 points of 30 to 40 (finding 3). |

## 4. Errors in the tooling found while reading

- **A wrong miss in workshop-new-limit.** The expectation "the old limit is gone" matched the rationale of REQ-028 and REQ-031, which tells that the limit was changed from one week. An expectation can now leave out fields (`ignoring`), and this one leaves out `rationale`. All experiments were scored again with it.
  - The baseline goes from 3 of 3 misses to 1 of 3. Its `expectations_met` goes from 0.754 to 0.776.
  - In that 1 run, both limits are still current requirements, which is a real miss.
- **An expectation of sports-club-interviewee asked for what the rules forbid.** "The research is not done again" allowed no step of the corpus builder after the message. A persona rests on a document, so the corpus builder has to look for documents in the voice of the caretaker. The expectation is now "the plan is not made again": no step of the planner after the message. It still catches a run that does the work again from the plan, as repeat 3 of this run did. With both changes of this section, the baseline goes from 0.754 to 0.789, and this run goes to 0.853. With the 5 runs of section 5 added, this run is at 0.857.
- **A note to readers of the traces.** The notes of a step have one line `Tool entries_read: <title>` for each item read, while one call reads up to 21 items. Count the calls in the spans, not in the notes.

## 5. The 5 runs that were run again

These runs are scored in this experiment since 2026-12-29. The 5 runs, one each of building-maintenance, ferry-personas, fruit-cooperative, sports-club-interviewee and workshop-new-limit, all succeeded. Together they cost 9.27 USD, or 1.22 to 2.35 USD a run.
- sports-club-interviewee did not interview the caretaker, for the reason of finding 2.
- fruit-cooperative missed the weak signal.
- building-maintenance writes the alarm within five minutes (REQ-016), but also "No app and no writing needed to report a fault" (REQ-034), which contradicts the idea.

## 6. Suggested next steps

1. Let a requirement cite the idea as its source (#134), so that the numbers of the idea reach the specification (finding 1).
2. Treat what the user says about a stakeholder as evidence for a persona, or let the router send the directive to the persona generator as well (finding 2). This needs a decision on the grounding rule.
3. Read the cost again on the newest code, which makes the last turn of a loop run only the tools it was given. Then turn on the prompt cache of the provider, because the validator, the analyst and the backlog manager send their history again on every turn (finding 4).
4. Shorten the interview plan to what six turns can cover, or raise `max_turns` (finding 3).
5. Have the team review the expectations and these scores.
