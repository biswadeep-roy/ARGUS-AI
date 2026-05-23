"""Repository layer — thin async helpers around the ORM models."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from argus.db.models import FindingRecord, Repository, Review, User
from argus.schemas.finding import Finding
from argus.schemas.review import ReviewRequest, ReviewStatus
from argus.schemas.user import UserCreate


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_email(self, email: str) -> User | None:
        res = await self.session.execute(
            select(User).where(User.email == email)
        )
        return res.scalar_one_or_none()

    async def get_by_id(self, user_id: UUID) -> User | None:
        return await self.session.get(User, user_id)

    async def create(
        self,
        payload: UserCreate,
        hashed_password: str,
    ) -> User:
        user = User(
            email=payload.email,
            hashed_password=hashed_password,
            full_name=payload.full_name,
        )

        self.session.add(user)
        await self.session.commit()
        await self.session.refresh(user)

        return user


class RepoStore:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create(
        self,
        full_name: str,
        *,
        installation_id: int | None = None,
        default_branch: str | None = None,
    ) -> Repository:
        """Idempotently upsert a Repository row.

        Concurrent webhook deliveries can hit this method simultaneously for
        the same ``full_name``. The naive "SELECT then INSERT" pattern races,
        so we catch the unique-constraint violation and re-select the row
        that the other transaction inserted.
        """

        existing = await self._select(full_name)
        if existing is not None:
            return await self._maybe_update(
                existing,
                installation_id,
                default_branch,
            )

        repo = Repository(
            full_name=full_name,
            installation_id=installation_id,
            default_branch=default_branch,
        )

        self.session.add(repo)

        try:
            await self.session.commit()

        except IntegrityError:
            # Lost the race — another transaction inserted the row first.
            await self.session.rollback()

            again = await self._select(full_name)
            if again is None:
                # Truly something else; re-raise so caller sees it.
                raise

            return await self._maybe_update(
                again,
                installation_id,
                default_branch,
            )

        await self.session.refresh(repo)
        return repo

    async def _select(self, full_name: str) -> Repository | None:
        res = await self.session.execute(
            select(Repository).where(
                Repository.full_name == full_name
            )
        )

        return res.scalar_one_or_none()

    async def _maybe_update(
        self,
        repo: Repository,
        installation_id: int | None,
        default_branch: str | None,
    ) -> Repository:
        changed = False

        if (
            installation_id
            and repo.installation_id != installation_id
        ):
            repo.installation_id = installation_id
            changed = True

        if (
            default_branch
            and repo.default_branch != default_branch
        ):
            repo.default_branch = default_branch
            changed = True

        if changed:
            await self.session.commit()
            await self.session.refresh(repo)

        return repo


class ReviewStore:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_pending(
        self,
        repository_id: UUID,
        request: ReviewRequest,
    ) -> Review:
        rev = Review(
            repository_id=repository_id,
            pr_number=request.pr_number,
            head_sha=request.head_sha,
            base_sha=request.base_sha,
            status=ReviewStatus.PENDING.value,
        )

        self.session.add(rev)

        await self.session.commit()
        await self.session.refresh(rev)

        return rev

    async def get(self, review_id: UUID) -> Review | None:
        return await self.session.get(Review, review_id)

    async def mark_running(self, review_id: UUID) -> None:
        rev = await self.session.get(Review, review_id)

        if rev is None:
            return

        rev.status = ReviewStatus.RUNNING.value
        rev.started_at = datetime.now(UTC)

        await self.session.commit()

    async def save_result(
        self,
        review_id: UUID,
        *,
        status: ReviewStatus,
        verdict: str | None,
        summary_text: str | None,
        findings: list[Finding],
        metrics: dict[str, Any] | None,
        error: str | None,
        duration_seconds: float | None,
    ) -> None:
        rev = await self.session.get(Review, review_id)

        if rev is None:
            return

        rev.status = status.value
        rev.verdict = verdict
        rev.summary_text = summary_text
        rev.findings_count = len(findings)

        rev.blocking_count = sum(
            1 for f in findings if f.is_blocking
        )

        rev.metrics = metrics
        rev.error = error
        rev.duration_seconds = duration_seconds
        rev.completed_at = datetime.now(UTC)

        for f in findings:
            self.session.add(
                FindingRecord(
                    review_id=review_id,
                    file_path=f.file_path,
                    line_start=f.line_start,
                    line_end=f.line_end,
                    severity=f.severity.value,
                    category=f.category.value,
                    title=f.title,
                    message=f.message,
                    rule_id=f.rule_id,
                    tool=f.tool,
                    confidence=f.confidence,
                )
            )

        await self.session.commit()

    async def list_recent(
        self,
        limit: int = 50,
    ) -> list[Review]:
        res = await self.session.execute(
            select(Review)
            .order_by(Review.created_at.desc())
            .limit(limit)
        )

        return list(res.scalars().all())