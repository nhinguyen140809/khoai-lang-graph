"""The repositories of the accounts over their tables, in the transaction of the caller.

The tables keep times without a time zone, in UTC; a time read back is given its zone, so the
domain compares aware times only.
"""
