"""The words of the errors that end a run when it reaches one of its limits or its process stops:
the `detail` that the run keeps with its error code, or the step with its reason."""

MONTH_BUDGET_SPENT = "The monthly budget of {budget} US dollars is spent."
RUN_COST_LIMIT = "The run reached its cost limit of {limit} US dollars."
STEP_LIMIT_REACHED = "The run reached its limit of {max_steps} steps."
STEP_TOO_LONG = "The step took longer than {seconds:g} seconds."
TOOL_TOO_LONG = "The tool {tool} took longer than {seconds:g} seconds."
SERVER_RESTARTED = "The server restarted while the run was working."
STEP_LOST = "The process that ran the step stopped; the step runs again."
REPLY_LOST = "The process that answered stopped; the answer is written again."
GIVEN_UP = "The run was started again several times, and each time it stopped before its end."
