"""The nodes of the requirements engineering graph (version 2).

The topology follows `definition.v2.json` exactly: planner -> corpus_builder ->
stakeholder_miner -> persona_generator -> checkpoint_personas -> the interview loop ->
analyst -> (rework_elicitation | checkpoint_analysis) -> requirement_engineer ->
checkpoint_spec -> backlog_manager -> validator. Each role has its own module here. The
research stage (MAJ-EVAL, arXiv:2507.21028) grounds the personas in real
documents: the corpus builder curates search hits into source documents, the
miner pulls stakeholder observations with verbatim evidence out of them, and
the persona generator builds every persona from the observations, rejecting
any evidence quote that does not appear in the mined record. Checkpoint
options walk the conditional edges named after them; the analyst verdict
decides whether the stakeholders are interviewed again; the validator ends a
still-failing run at the iteration limit instead of failing the run.

Every agent node calls its model through `model_calls.invoke`, never a hard-coded
model, and returns a structured output model, never prose. A node reads
the project through the entries of its step and writes each artifact and
link to the changes of its step, which enforce the domain rules; the state
keeps references only. A node failure becomes an error update that drains
the run to the graph exit (`step.safe_node`). Nothing here imports FastAPI
or the features layer.
"""
