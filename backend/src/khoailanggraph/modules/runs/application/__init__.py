"""The operations of the runs that change a run, and what they need from outside the module.

The run state store is the group of ports through which a walk reads and keeps the state of its
run, each in the transaction of the walk: `RunStore` (the run), `RunStepStore` (its steps),
`InterruptStore` (its interrupts and their answers), `RunEventLog` (its log) and
`RunDirectiveSink` (its directives). It is split by group of operations, so that a caller
depends only on the ports it uses.
"""
