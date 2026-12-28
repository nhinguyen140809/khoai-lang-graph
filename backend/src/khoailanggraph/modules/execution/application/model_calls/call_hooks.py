"""What a run does around each call of a model: its limits before the call, its notes while the
model writes, and its usage after the call. A new limit is a guard of its own, added where the
hooks are built."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING

from khoailanggraph.modules import model_access, workflow

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.execution.application.model_calls.call_guards import CallGuard
    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.modules.execution.application.walk.step_execution import StepExecution
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.types.model_id import ModelId


class RunCallHooks(model_access.ModelCallHooks):
    """Around each call of a model: the limits before it, its notes during it, the usage after."""

    def __init__(
        self,
        walk: RunWalk,
        steps: StepExecution,
        max_notes_per_answer: int,
        guards: Sequence[CallGuard],
    ) -> None:
        self.walk = walk
        self.steps = steps
        self.max_notes_per_answer = max_notes_per_answer
        self.guards = guards
        # The calls of the tools of one turn run in threads of their own, and a tool may call a
        # model: each thread reads the notes of its own call.
        self._calls = threading.local()

    @property
    def notes(self) -> workflow.IncrementalNoteParser:
        """The notes of the call that this thread makes."""
        parser = getattr(self._calls, "notes", None)
        if parser is None:
            parser = workflow.IncrementalNoteParser(self.max_notes_per_answer)
            self._calls.notes = parser
        return parser

    def before_call(self) -> None:  # noqa: D102 - older than the rule
        self._calls.notes = workflow.IncrementalNoteParser(self.max_notes_per_answer)
        # The notes and the key numbers of the step so far are committed before the wait for the
        # model, so that no write lock is held while it works.
        with self.walk.session_lock:
            self.walk.commit()
            for guard in self.guards:
                guard.check()

    def on_text(self, text: str) -> None:  # noqa: D102 - older than the rule
        notes = self.notes.feed(text)
        with self.walk.session_lock:
            self.steps.buffer_text(text)
            # A note is sent as soon as the model has written it, not when the whole answer is
            # done.
            for note in notes:
                self.steps.stream_note(note)

    def after_call(self, model_id: ModelId, usage: UsageTotals) -> None:  # noqa: D102 - older than the rule
        with self.walk.session_lock:
            self.steps.add_call(model_id, usage)
            self.walk.commit()  # paid, also when the process stops before the end of the step
