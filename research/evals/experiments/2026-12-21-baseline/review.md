# Review of 2026-12-21-baseline

- **Reader:** an AI assistant, on 2026-12-21. The team should re-read a part of the runs and correct the scores below.
- **Scope:**
  - Run 1 of each case was read. For translation-desk, all three runs failed, and run 1 was read up to the point where it stopped.
  - The other runs were read only where `summary.md` showed a missed expectation or a failure.
- **Rubric:** the rubric of the evaluation chapter of the report: package, requirement, user story, and personas and interviews. Each score is from 1 to 5.
- **Limit:** one reader, one run per case. The scores show where to look. They are not a measurement.

## 1. Failed runs

All 8 failed runs stop in the same place:
- The validator writes a value outside the list into `issues[].category`. The values were `open_issue`, `open_issues`, `consistency` and `terminology`.
- The answer goes back to the model, but the model repeats the value.
- The step that settles an answer without the model finds no close value (`closest: None`), and the node fails.

| Case | Runs | Values given |
| --- | --- | --- |
| translation-desk | 1, 2, 3 | `open_issue`, `terminology`, `consistency` |
| bakery-interview-again | 2, 3 | `consistency`, `open_issue`, `open_issues` |
| building-maintenance | 2 | `open_issue` |
| sports-club-interviewee | 3 | `open_issue`, `consistency` |
| workshop-new-limit | 2 | `consistency` |

The model mixes up the category of an issue (the stage where the issue arose) with the kind of the issue (open issue, conflict). One fix would remove all 8 failures, which are 27 percent of the runs. Two ways to do it:
- Say in the validator prompt what the category means, and list the five values there.
- Or record such an issue under a neutral category with a warning, instead of failing the node.

## 2. Findings across the cases

Ordered from the largest effect to the smallest.

1. **What the idea states is lost.** The web documents and the simulated interviews decide the content, and the idea comes second.
   - translation-desk: the specification is about how a freelancer spots a fake job offer. None of the four numbers in the idea is there (one hour, four hours, second person, 90 days).
   - fruit-cooperative: the idea is a cooperative that collects the orders of traders and splits them fairly among the households. The specification records the sales of one household. REQ-024 even says that a household does not have to go through the cooperative. The payment within 3 days is missing.
   - building-maintenance: the idea asks for an app with photos, assignment to a contractor and a status that everyone sees. The specification is built around the phone line. REQ-006 says that no app is needed. Nothing assigns work to a contractor, and the five-minute alarm is missing in 3 of 3 runs.
   - ferry-personas: the fixed number of car places per trip has no requirement. Wheelchair assistance, taken from a web document, fills 12 of the 31 requirements.
   - bakery-interview-again: the bread thrown away in the evening and the cakes sold out at noon are gone. The specification is about custom cakes that nobody collects.
   - The migration plan ([08-migration-plan.md](../../../../docs/architecture/agent-harness/08-migration-plan.md)) already has a row for this: a requirement may cite the idea as its source, together with #134.
2. **A rework adds requirements instead of changing them.**
   - workshop-new-limit: REQ-026 (at most 7 days) and REQ-029 (at most 14 days) are both in the specification. The old limit stays in 3 of 3 runs.
   - The same happens in bakery-interview-again (13 repeated requirements), ferry-personas (5) and sports-club-interviewee (3). Repeats are worded almost the same as the first copy.
3. **Rules that nobody stated become "must" requirements.** They come from a web document or from the answer of a simulated person.
   - vet-clinic: Tuesdays only for spays and neuters, and noon to two kept free.
   - sports-club-interviewee: 24 hours notice, a 50 percent charge, and one free reschedule every six months.
   - food-bank: food past its date "is still usable for another year or so". A simulated manager said this, and it is now REQ-014.
   - bakery-interview-again: payment before the cake is made (REQ-001), although the user answered that orders are paid in the shop.
4. **Stakeholders named by the idea are missing, while one type is interviewed twice.**
   - Missing: the contractor (building-maintenance), the client and the desk (translation-desk), the traders and the cooperative (fruit-cooperative), the front desk (vet-clinic) and the staff of the museum (museum-guide).
   - Interviewed twice: residents, freelancers, foot passengers and regular customers.
5. **An interview covers few of the points of its plan.** Each plan lists 24 to 53 points for each interviewee. Six turns cover 1 to 9 of them, and every interview stops at `max_turns`. Either the plan should be shorter or the limit of turns higher.
6. **Some requirements bind people, not the system.** Examples:
   - ferry-personas REQ-004 to REQ-009: staff give a windscreen sign, park the car beside the lift, and wait with a wheelchair.
   - vet-clinic REQ-017: staff treat owners with respect.
   - workshop-new-limit REQ-020 and REQ-021: the workshop stays a place to talk.
7. **The interviewer sometimes asks a person about work the person does not do.** In food-bank, the manager is asked about the last time she counted the food, and she answers that the volunteers count it.
8. **The validator writes the same issue twice.** In food-bank, "The notification channel is not set" and "... is not decided" appear as two issues. The pass rate of usability also appears twice.
9. **The research is done again after a message.** In sports-club-interviewee, the message only adds the caretaker, but the run reads 6 documents instead of 3. This happens in 3 of 3 runs.
10. **No input token is read from the cache** (`cache_read` is 0). This is known from the smoke run.

## 3. Scores by case

### Package

| Case | Coverage | Stakeholders | Relevance | Insight | Consistency | Feasibility | Usefulness |
| --- | --- | --- | --- | --- | --- | --- | --- |
| food-bank | 4 | 4 | 5 | 4 | 4 | 4 | 4 |
| building-maintenance | 2 | 2 | 4 | 3 | 3 | 4 | 2 |
| translation-desk | 1 | 2 | 2 | 2 | 4 | 4 | 1 |
| vet-clinic | 3 | 3 | 5 | 4 | 3 | 4 | 3 |
| museum-guide | 3 | 2 | 4 | 4 | 4 | 3 | 3 |
| fruit-cooperative | 1 | 2 | 3 | 3 | 2 | 4 | 1 |
| ferry-personas | 2 | 3 | 4 | 4 | 2 | 4 | 2 |
| bakery-interview-again | 2 | 3 | 4 | 3 | 1 | 4 | 2 |
| workshop-new-limit | 2 | 3 | 4 | 3 | 1 | 4 | 2 |
| sports-club-interviewee | 4 | 4 | 4 | 3 | 2 | 3 | 3 |
| Mean | 2.4 | 2.8 | 3.9 | 3.3 | 2.6 | 3.8 | 2.3 |

- Coverage and usefulness are the weakest criteria, because of findings 1 and 2.
- Relevance is high: the requirements are specific to the idea that the run worked on, even when that is not the idea that the user gave.

### Requirements

About 40 requirements of food-bank, vet-clinic, building-maintenance and sports-club-interviewee were read.

| Criterion | Score | Reason |
| --- | --- | --- |
| Necessary | 3 | Most are needed. Rules that nobody stated (finding 3) and requirements on staff (finding 6) are not. |
| Unambiguous | 4 | Most are precise. food-bank defines its terms. Terms such as "night" and "cold weather" are left open, and the validator reports them. |
| Singular | 5 | Each states one thing. Some are split further than needed, for example one requirement per kind of urgent problem in building-maintenance. |
| Verifiable | 4 | Each has acceptance criteria. Several non-functional requirements say that their threshold is not set yet. |
| Correct | 3 | Some contradict the idea or the answers of the user (findings 1 and 3). |

### User stories

About 30 stories were read, in the same runs.

| Criterion | Score | Reason |
| --- | --- | --- |
| Independent | 4 | Most stand alone. Notification and confirmation stories depend on the rota story. |
| Negotiable | 4 | Most state a need. A few fix the channel, for example a note through the door. |
| Valuable | 5 | Each has a role, a goal and a benefit. |
| Estimable | 4 | Each has points. building-maintenance gives no points to its epics. |
| Small | 5 | 1 to 8 points. |
| Testable | 4 | Each has Given, When, Then criteria. Most stories have only one criterion. |

### Personas and interviews

| Criterion | Score | Reason |
| --- | --- | --- |
| Realism | 5 | Named people with an age, a typical day, workarounds and their own words. |
| Distinctness | 3 | Different within a run, but often two of the same type while another type is missing (finding 4). |
| Grounding | 4 | 96 percent rest on an observation. Several observations quote a survey and not a person. |
| Question quality | 4 | Open questions about a past event ("think of the last time ..."), with follow-ups on the previous answer. Some questions miss the role of the person (finding 7). |
| Answer consistency | 4 | The answers stay in character. A person who does not know something says so. |
| Usefulness | 4 | Each interview brings out workarounds and failures that become requirements. Some of these were invented (finding 3). |

## 4. Errors in the tooling found while reading

- The page of a run sorted the messages of an interview by key, so message 10 came before message 2. Fixed in `publish.py`. The pages in `runs/` were written again with the fix. They are not in the repository; the team shares them outside it.
- An observation has no title, so its heading read "Stakeholder observation:  (OBS-001)". It now reads "Stakeholder observation (OBS-001)". A speaker is named by the name of the participant, not by the key of the persona.

## 5. Suggested next steps

1. Fix the category of the validator (section 1) and run the failed cases again.
2. Carry what the idea states to the specification, as the plan describes (findings 1 and 3).
3. Let a rework change or remove a requirement instead of adding a new one (finding 2).
4. Make the planner name a stakeholder type for each group that the idea names (finding 4).
5. Have the team review the expectations and these scores. An LLM judge with this rubric could rate all 30 runs.
