"""GitHub webhook receiver.

Verifies the ``X-Hub-Signature-256`` HMAC, deserialises the payload, and
(if the event warrants it) enqueues a review job on the Celery worker.

Returns 200 quickly so GitHub does not retry. All heavy work happens in the
background.
"""

from __future__ import annotations

import json as _json

from fastapi import APIRouter, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from argus.api.deps import DBSession
from argus.core.github_auth import verify_webhook_signature
from argus.core.logging import get_logger
from argus.db.repositories import RepoStore, ReviewStore
from argus.schemas.review import ReviewRequest
from argus.schemas.webhook import PullRequestEvent

router = APIRouter()
logger = get_logger(__name__)


@router.post(
    "/github",
    summary="GitHub webhook ingress",
)
async def github_webhook(
    request: Request,
    db: DBSession,
    x_github_event: str | None = Header(default=None),
    x_hub_signature_256: str | None = Header(default=None),
    x_github_delivery: str | None = Header(default=None),
) -> JSONResponse:
    body = await request.body()

    verify_webhook_signature(
        body,
        x_hub_signature_256,
    )

    if x_github_event == "ping":
        return JSONResponse({"pong": True})

    if x_github_event != "pull_request":
        # We accept (200) but ignore — keeps GitHub from retrying.
        return JSONResponse(
            {
                "accepted": True,
                "event": x_github_event,
                "action_taken": "ignored",
            }
        )

    # Parse the body bytes we already read (cheaper than re-decoding via
    # request.json(), and safer because we control error handling).
    try:
        payload_json = _json.loads(body.decode("utf-8"))

    except (_json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning(
            "webhook_payload_unparseable",
            error=str(exc),
        )

        raise HTTPException(
            status_code=400,
            detail="Malformed JSON body",
        ) from exc

    try:
        event = PullRequestEvent.model_validate(payload_json)

    except ValidationError as exc:
        # The signature was valid, so the request *is* from GitHub — they may
        # have introduced a new event shape we don't know about yet. Accept,
        # do nothing, and log so we can update the schema.
        logger.info(
            "webhook_payload_unrecognised",
            event=x_github_event,
            error=str(exc),
        )

        return JSONResponse(
            {
                "accepted": True,
                "action_taken": "ignored",
                "reason": "unrecognised payload",
            }
        )

    if not event.should_review:
        return JSONResponse(
            {
                "accepted": True,
                "action_taken": "skipped",
                "reason": (
                    f"action={event.action} "
                    f"draft={event.pull_request.draft} "
                    f"state={event.pull_request.state}"
                ),
            }
        )

    review_request = ReviewRequest(
        repo_full_name=event.repository.full_name,
        pr_number=event.pull_request.number,
        installation_id=(
            event.installation.id
            if event.installation
            else None
        ),
        head_sha=event.pull_request.head.sha,
        base_sha=event.pull_request.base.sha,
    )

    repo_store = RepoStore(db)
    review_store = ReviewStore(db)

    repo = await repo_store.get_or_create(
        review_request.repo_full_name,
        installation_id=review_request.installation_id,
        default_branch=event.repository.default_branch,
    )

    rev = await review_store.create_pending(
        repo.id,
        review_request,
    )

    from argus.workers.tasks import run_review_task

    run_review_task.delay(str(rev.id))

    logger.info(
        "webhook_review_enqueued",
        delivery=x_github_delivery,
        review_id=str(rev.id),
        repo=review_request.repo_full_name,
        pr=review_request.pr_number,
    )

    return JSONResponse(
        status_code=status.HTTP_202_ACCEPTED,
        content={
            "accepted": True,
            "review_id": str(rev.id),
        },
    )