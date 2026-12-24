"""The composition root: what an entry point builds once and hands to the modules.

The API application, the worker and the evaluation harness each start here. `container` builds the
shared services, `table_registry` registers the tables of every module, and `adapters/` fills the
ports that a module declares with what another module offers, since neither of the two may import
the other.
"""
