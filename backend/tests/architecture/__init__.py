"""Rules about the structure of the code that the linters cannot check.

Each rule is a module of this package: what it finds, and its baseline in `baseline/`, the
places that broke it when it was added. `test_rules.py` runs every rule the same way: new code
adds nothing to a baseline, and an entry that no longer breaks the rule is removed, so that the
baselines only shrink.
"""
