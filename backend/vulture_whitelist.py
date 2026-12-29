"""Names that vulture reports as unused but that are used in a way it cannot see.

Each entry says why it stays. Remove an entry when its name goes away.
"""

# Parameters of the LangChain callback signature, which the callback manager passes by name.
parent_run_id  # noqa: B018, F821
serialized  # noqa: B018, F821
kwargs  # noqa: B018, F821
# A parameter of the SQLAlchemy column type methods, which SQLAlchemy passes by position.
dialect  # noqa: B018, F821
# A parameter of the `read` method that the protocol of an uploaded file declares, as Starlette's
# UploadFile has it; a protocol method has no body that could use it.
size  # noqa: B018, F821
# Parameters of the `stream` method that the protocol of a compiled graph declares, as LangGraph
# has it; a protocol method has no body that could use them.
stream_mode  # noqa: B018, F821
durability  # noqa: B018, F821
