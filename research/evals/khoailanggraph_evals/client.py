"""A user of the app: signs in, sends the messages of a case and answers its reviews.

Everything goes through the API of the product, so a run takes the same path as one that is started
in the web app."""

from __future__ import annotations

import re
import secrets
from collections import Counter
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from httpx import AsyncClient, Response

    from khoailanggraph_evals.cases import Answer, Case
    from khoailanggraph_evals.records import Job

API = "/api/v1"
PAGE_SIZE = 100
# The address of the user of a run: each run signs up a user of its own, so that the runs that share
# a database share no account.
EMAIL = "evals-{account}@example.com"
# How many bytes of random digits tell the user of a run apart.
ACCOUNT_DIGITS = 8
INTERRUPTED = "interrupted"
SUCCEEDED = "succeeded"


class AppClient:
    """The calls that a case needs."""

    def __init__(self, http: AsyncClient) -> None:
        self._http = http

    async def get(self, path: str, **params: str) -> Any:  # noqa: ANN401 - the JSON of a response
        """The body of a GET."""
        return _body(await self._http.get(API + path, params=params))

    async def post(self, path: str, body: Mapping[str, Any]) -> Any:  # noqa: ANN401 - as above
        """The body of the response to a POST."""
        return _body(await self._http.post(API + path, json=body))

    async def every(self, path: str, **params: str) -> list[dict[str, Any]]:
        """The items of every page of a list."""
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            more = {"cursor": cursor} if cursor else {}
            page = await self.get(path, limit=str(PAGE_SIZE), **params, **more)
            items += page["items"]
            cursor = page["next_cursor"]
            if cursor is None:
                return items

    async def sign_in(self) -> None:
        """Register a user of its own and sign in."""
        account = {
            "email": EMAIL.format(account=secrets.token_hex(ACCOUNT_DIGITS)),
            "password": secrets.token_urlsafe(),
        }
        await self.post("/auth/register", {**account, "display_name": "Evals"})
        await self.post("/auth/login", account)


def _body(response: Response) -> Any:  # noqa: ANN401 - the JSON of a response
    if response.is_error:
        msg = f"{response.request.method} {response.request.url.path}: {response.text}"
        raise RuntimeError(msg)
    return response.json() if response.content else None


def answer_to(question: Mapping[str, Any], answers: Sequence[Answer]) -> dict[str, Any] | None:
    """The scripted answer to a question, or None, which takes the proposal of the app."""
    for answer in answers:
        if not re.search(answer.question, question["prompt"], re.IGNORECASE):
            continue
        own_words = [choice["key"] for choice in question["choices"] if choice.get("requires_text")]
        return {"choice_keys": own_words, "text": answer.text}
    return None


def decision_on(case: Case, interrupt: Mapping[str, Any], visit: int) -> dict[str, Any]:
    """What the user of the case does at an interrupt, as the body of a resume."""
    scripted = next(
        (
            decision
            for decision in case.decisions
            if decision.checkpoint == interrupt["node"] and decision.visit == visit
        ),
        None,
    )
    proposed = next((o["key"] for o in interrupt["options"] if o.get("is_default")), None)
    body: dict[str, Any] = {"interrupt_id": interrupt["id"], "option": proposed}
    if scripted is None:
        return body
    given = {
        question["key"]: answer
        for question in interrupt["questions"]
        if (answer := answer_to(question, scripted.answers)) is not None
    }
    return {
        **body,
        "option": scripted.option or proposed,
        "feedback": scripted.feedback,
        "answers": given,
    }


class CaseWalk:
    """The walk of one case through the app."""

    def __init__(self, client: AppClient, job: Job) -> None:
        self._client = client
        self._job = job
        self._visits: Counter[str] = Counter()
        self.project_id = ""
        self.runs: list[dict[str, Any]] = []
        self.reviews: list[dict[str, Any]] = []

    async def walk(self) -> None:
        """Send the idea and then each message; a run that fails ends the case."""
        case = self._job.case
        await self._client.sign_in()
        project = await self._client.post(
            "/projects", {"name": case.title, "output_language": case.language}
        )
        self.project_id = project["id"]
        thread = await self._client.post(f"/projects/{self.project_id}/threads", {})
        for message in (case.idea, *case.messages):
            run = await self._send(thread["id"], message)
            self.runs.append(run)
            if run["status"] != SUCCEEDED:
                return

    async def _send(self, thread_id: str, message: str) -> dict[str, Any]:
        """The run that the message started, after it has ended."""
        job = self._job
        body: dict[str, Any] = {
            "content": message,
            "run_config": {
                "review_checkpoints": job.case.checkpoints,
                "max_steps": job.max_steps,
                "max_cost_usd": job.max_run_cost_usd,
                "parameters": job.variant.parameters,
            },
            "models": job.variant.models,
        }
        sent = await self._client.post(f"/threads/{thread_id}/messages", body)
        run: dict[str, Any] = sent["run"]
        while run["status"] == INTERRUPTED:
            run = await self._answer(run["id"])
        return run

    async def _answer(self, run_id: str) -> dict[str, Any]:
        (interrupt,) = await self._client.every(f"/runs/{run_id}/interrupts", status="pending")
        node = interrupt["node"]
        self._visits[node] += 1
        body = decision_on(self._job.case, interrupt, self._visits[node])
        self.reviews.append({"checkpoint": node, "visit": self._visits[node], **body})
        run: dict[str, Any] = await self._client.post(f"/runs/{run_id}/resume", body)
        return run

    async def outcome(self) -> dict[str, Any]:
        """The project as it is now, with everything that the metrics read."""
        project = f"/projects/{self.project_id}"
        return {
            "runs": self.runs,
            "steps": {
                run["id"]: await self._client.every(f"/runs/{run['id']}/steps") for run in self.runs
            },
            "interrupts": {
                run["id"]: await self._client.every(f"/runs/{run['id']}/interrupts")
                for run in self.runs
            },
            "artifacts": await self._client.every(f"{project}/artifacts"),
            "items": await self._client.every(f"{project}/items"),
            "links": await self._client.every(f"{project}/trace-links"),
        }
