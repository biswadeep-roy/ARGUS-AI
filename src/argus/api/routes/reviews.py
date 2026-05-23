"""Review routes — manual trigger, fetch, list."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from argus.api.deps import CurrentUser, DBSession
from argus.db.repositories import RepoStore, ReviewStore
from argus.schemas.review import (
    ReviewRequest,
    ReviewStatus,
    ReviewSummary,
    ReviewVerdict,
)

router = APIRouter()


def _to_summary(
    rev,
    *,
    repo_full_name: str,
) -> ReviewSummary:  # type: ignore[no-untyped-def]
    """Build a ReviewSummary from an ORM row plus its repo full name.

    The caller is responsible for resolving the repo's ``full_name`` because
    it lives on the Repository table; passing it here makes the function
    pure and removes the misleading temporary-UUID-as-string hack.
    """

    return ReviewSummary(
        id=rev.id,
        status=ReviewStatus(rev.status),
        repo_full_name=repo_full_name,
        pr_number=rev.pr_number,
        verdict=ReviewVerdict(rev.verdict) if rev.verdict else None,
        findings_count=rev.findings_count or 0,
        blocking_count=rev.blocking_count or 0,
        created_at=rev.created_at,
        completed_at=rev.completed_at,
    )


@router.post(
    "",
    response_model=ReviewSummary,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Manually trigger a code review for an open PR",
)
async def create_review(
    payload: ReviewRequest,
    db: DBSession,
    _user: CurrentUser,
) -> ReviewSummary:
    repo_store = RepoStore(db)
    review_store = ReviewStore(db)

    repo = await repo_store.get_or_create(
        payload.repo_full_name,
        installation_id=payload.installation_id,
    )

    rev = await review_store.create_pending(repo.id, payload)

    from argus.workers.tasks import run_review_task  # local to avoid cycle

    run_review_task.delay(str(rev.id))

    return _to_summary(
        rev,
        repo_full_name=payload.repo_full_name,
    )


@router.get(
    "/{review_id}",
    response_model=ReviewSummary,
    summary="Get a review summary",
)
async def get_review(
    review_id: UUID,
    db: DBSession,
    _user: CurrentUser,
) -> ReviewSummary:
    from argus.db.models import Repository

    review_store = ReviewStore(db)

    rev = await review_store.get(review_id)

    if rev is None:
        raise HTTPException(
            status_code=404,
            detail="Review not found",
        )

    repo = await db.get(Repository, rev.repository_id)

    return _to_summary(
        rev,
        repo_full_name=repo.full_name if repo else "",
    )


@router.get(
    "",
    response_model=list[ReviewSummary],
    summary="List recent reviews",
)
async def list_reviews(
    db: DBSession,
    _user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[ReviewSummary]:
    from argus.db.models import Repository

    review_store = ReviewStore(db)

    rows = await review_store.list_recent(limit=limit)

    summaries: list[ReviewSummary] = []

    repo_cache: dict = {}

    for rev in rows:
        if rev.repository_id not in repo_cache:
            repo_cache[rev.repository_id] = await db.get(
                Repository,
                rev.repository_id,
            )

        repo = repo_cache[rev.repository_id]

        summaries.append(
            _to_summary(
                rev,
                repo_full_name=repo.full_name if repo else "",
            )
        )

    return summaries