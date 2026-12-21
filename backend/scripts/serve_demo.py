#!/usr/bin/env python
"""Serve the API with the scripted model and the fixture corpus, for browsing the web app and for
its end-to-end tests without a gateway key.

    DATABASE_URL="sqlite:///$(pwd)/data/e2e.db" uv run python scripts/serve_demo.py [--port 8001]

Seed the database first (`scripts/seed_demo.py --reset`). Every role answers with the scripted
model, so a run finishes in seconds and costs nothing. The review checkpoints follow the
`DEFAULT_REVIEW_CHECKPOINTS` setting, or the `run_config` of the message that starts the run.
"""

from __future__ import annotations

import argparse
import faulthandler
import sys
import threading
import time
from pathlib import Path

import uvicorn

# The test doubles live with the test suite; the script reaches them through its directory.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from pydantic import BaseModel

from khoailanggraph.main import app
from support.fake_llm import set_call_delay
from support.hermetic import install_fake_provider


class ModelDelay(BaseModel):
    seconds: float


def write_stacks(every_seconds: float) -> None:
    """Write now and then what each thread is doing, to see later what a slow run waited for."""
    while True:
        time.sleep(every_seconds)
        print(f"stacks at {time.strftime('%H:%M:%S', time.gmtime())} UTC", flush=True)
        faulthandler.dump_traceback(file=sys.stdout)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--stacks-every", type=float, metavar="SECONDS")
    args = parser.parse_args()
    if args.stacks_every:
        threading.Thread(target=write_stacks, args=(args.stacks_every,), daemon=True).start()
    install_fake_provider()

    @app.post("/test-support/model-delay", status_code=204)
    async def model_delay(body: ModelDelay) -> None:  # noqa: RUF029 - FastAPI runs a sync route in a thread
        """Make each call of the scripted model wait, to watch a run while it works."""
        set_call_delay(body.seconds)

    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
