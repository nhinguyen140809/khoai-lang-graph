# Concepts

The words that the app uses and that no field or kind of document explains on its own. The meaning of a field, of a kind of item or of a fixed value is in the [content schemas](../schemas/README.md).

## Requirement

A statement of something that a product must do, or of a quality or a limit that it must meet.

## Functional requirement

A requirement that says what the product must do.

## Non-functional requirement

A requirement that says how well the product must work, such as how fast or how secure it is. The app shows its type as Quality.

## Requirements elicitation

The activity of finding out from stakeholders what they need. The app does it by interviews with personas.

## Stakeholder

A person or a group that a product affects, and that therefore has an interest in it.

## Persona

A fictional character that represents a group of stakeholders. The app builds each persona from what people wrote in the documents that it found, and the persona answers the questions of the interview. Its answers are not the words of a real person.

## Traceability

The ability to follow a requirement back to where it came from and forward to what was built from it. The app keeps it as trace links between the items.

## Trace link

A connection between two items that says how one relates to the other, for example that a requirement is based on an answer of an interview. Some links quote the words that they rest on.

## MoSCoW

A scheme that sorts requirements by priority into must have, should have, could have, and won't have this time.

## INVEST

Six qualities of a good user story: independent, negotiable, valuable, estimable, small and testable.

## Verification

The activity of checking that the written requirements are clear, complete, consistent and testable. The app does it after it writes the user stories, and puts the problems in the verification report.

## Validation

The activity of checking that the requirements describe the product that its users want. In the app, the user judges this at the reviews.

## Review

A point where a run stops and waits until the user has read a result, answered its questions and decided whether the work goes on.

## Run

One walk of the agents through the steps of the work, which a message of the user starts.

## Review status

Where a document or an item stands in the review of the user.

- **Needs review** (`draft`): The user has not approved it yet.
- **Approved** (`approved`): The user accepted it at a review.
- **Rejected** (`rejected`): The user did not accept it.
- **Replaced** (`superseded`): A newer item took its place; this one is kept as history.

## Run status

Where a run stands.

- **Starting** (`queued`): The run waits for its turn to begin.
- **Working** (`running`): The agents are working.
- **Waiting for you** (`interrupted`): The run stopped at a review and waits for the decision of the user.
- **Done** (`succeeded`): The run reached its end.
- **Failed** (`failed`): An error stopped the run.
- **Stopped** (`cancelled`): The run was stopped before its end.
