"""Celery task entrypoint for review jobs."""

from __future__ import annotations

import asyncio
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from argus.core.logging import get_logger
from argus.db import AsyncSessionLocal
from argus.db.repositories import ReviewStore
from argus.schemas.review import ReviewRequest, ReviewStatus
from argus.workers.celery_app import celery_app
from argus.workers.runner import execute_review

logger = get_logger(__name__)


@celery_app.task(
    name="argus.run_review",
    bind=True,
    autoretry_for=(Exception,),
    max_retries=2,
    retry_backoff=True,
    retry_backoff_max=120,
)
def run_review_task(self, review_id: str) -> str:  # type: ignore[no-untyped-def]
    logger.info("worker_task_received", review_id=review_id, attempt=self.request.retries)
    asyncio.run(_run(UUID(review_id)))
    return review_id


async def _run(review_id: UUID) -> None:
    async with AsyncSessionLocal() as session:
        await _execute(session, review_id)


async def _execute(session: AsyncSession, review_id: UUID) -> None:
    store = ReviewStore(session)
    rev = await store.get(review_id)
    if rev is None:
        logger.warning("review_not_found", review_id=str(review_id))
        return

    from argus.db.models import Repository

    repo_row = await session.get(Repository, rev.repository_id)
    if repo_row is None:
        await store.save_result(
            review_id=review_id,
            status=ReviewStatus.FAILED,
            verdict=None,
            summary_text=None,
            findings=[],
            metrics=None,
            error="Repository row missing",
            duration_seconds=None,
        )
        return

    request = ReviewRequest(
        repo_full_name=repo_row.full_name,
        pr_number=rev.pr_number,
        installation_id=repo_row.installation_id,
        head_sha=rev.head_sha,
        base_sha=rev.base_sha,
    )
    await store.mark_running(review_id)

    # Production worker path: always post the synthesised review to GitHub.
    # The CLI path defaults to dry-run; the worker is the production sink.
    result = execute_review(request, review_id=review_id, post_to_github=True)

    await store.save_result(
        review_id=review_id,
        status=result.status,
        verdict=result.verdict.value if result.verdict else None,
        summary_text=result.summary_text,
        findings=result.findings,
        metrics=result.metrics,
        error=result.error,
        duration_seconds=result.duration_seconds,
    )
    logger.info(
        "review_persisted",
        review_id=str(review_id),
        status=result.status.value,
        verdict=result.verdict.value if result.verdict else None,
        findings=len(result.findings),
    )