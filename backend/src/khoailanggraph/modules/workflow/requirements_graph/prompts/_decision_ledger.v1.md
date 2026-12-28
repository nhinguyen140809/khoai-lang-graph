<!-- The part of the instruction of a step that lists what the user already answered to the
questions of the agents in the project, so that no agent asks it again. -->

The user already answered these questions in this project. Each line gives the key of the question, the question and the answer. Follow each answer as a decision of the user and do not ask it again, since the user would have to answer the same thing twice. When something has changed so that an answer may no longer hold, you may ask again: give the question the same key, so that the new answer takes the place of the old one, and say in the question what changed.
{{ decisions }}
