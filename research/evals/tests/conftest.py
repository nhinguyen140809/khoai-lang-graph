"""The tests of the evaluation reach no database of the developer."""

import os

# A run that the tests start keeps a SQLite file of its own, whatever database backend/.env names:
# a variable of the process outranks that file.
os.environ["DATABASE_URL"] = "sqlite://"  # noqa: TID251 - the environment of the processes it starts
