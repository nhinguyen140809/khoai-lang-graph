"""A step that asked the user stops until the user answers."""


class StepWaitsForUser(Exception):  # noqa: N818 - it is a signal of the walk, not an error
    """A step asked the user and waits for the answer: the code between the node and the walk lets
    it through, and the walk of the run stops until the user answers. `signal` is what the graph
    raised to stop, which the walk raises again where the graph catches it."""

    def __init__(self, signal: Exception) -> None:
        super().__init__("the step waits for the user")
        self.signal = signal
