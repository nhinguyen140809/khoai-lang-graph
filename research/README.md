# Evaluation harness

Runs the compared methods on the scenarios without the API or a database, and writes the files
for the human raters. The design is in `docs/architecture/experiments.md`.

Run from `backend/`:

```bash
export MODELS_CONFIG_FILE="$PWD/../research/config/models.yaml" PYTHONPATH=../research/src
uv run --no-sync python -m khoailanggraph_research <scenario> --out ../research/experiments/<name>
uv run --no-sync python -m khoailanggraph_research <scenario> --method zero_shot --out ../research/experiments/<name>
uv run --no-sync python -m khoailanggraph_research <scenario> --method without_grounding --out ../research/experiments/<name>
uv run --no-sync python -m khoailanggraph_research.export ../research/experiments/<name>
```

`human-evaluation/raters/` is sent to the raters. `human-evaluation/private/key.csv` links each
package code to its method and stays with the team.

Tests, without model calls: `uv run --no-sync pytest -c pyproject.toml --rootdir . ../research/tests`.
Lint from this folder: `../backend/.venv/bin/ruff check .`

Not built yet: MetaGPT-WritePRD, MARE, QUARE, iReDev, the
`llm_judge` and the metrics.

Known limits: the models take no seed; the prices in `config/models.yaml` are not those of the
gateway, so `cost_usd` is an estimate to be replaced.
