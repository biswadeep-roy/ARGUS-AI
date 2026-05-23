"""Review-lifecycle schemas."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from argus.schemas.finding import Finding, Severity


class ReviewStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ReviewVerdict(str, Enum):
    """Final review decision returned to GitHub."""

    APPROVE = "APPROVE"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    COMMENT = "COMMENT"


class ReviewRequest(BaseModel):
    """Payload to start a review job."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "repo_full_name": "biswadeep-roy/example-repo",
                "pr_number": 42,
                "installation_id": 12345,
                "head_sha": "abc123def456",
                "base_sha": "789ghi012jk1",
            }
        }
    )

    repo_full_name: str = Field(..., min_length=3, max_length=200)
    pr_number: int = Field(..., ge=1)

    installation_id: int | None = Field(
        None,
        description="None when using PAT auth",
    )

    head_sha: str = Field(..., min_length=7, max_length=64)
    base_sha: str = Field(..., min_length=7, max_length=64)


class ReviewSummary(BaseModel):
    id: UUID
    status: ReviewStatus
    repo_full_name: str
    pr_number: int

    verdict: ReviewVerdict | None = None

    findings_count: int = 0
    blocking_count: int = 0

    created_at: datetime
    completed_at: datetime | None = None


class ReviewResult(BaseModel):
    """Full review output."""

    id: UUID
    status: ReviewStatus

    request: ReviewRequest

    verdict: ReviewVerdict | None = None
    summary_text: str | None = None

    findings: list[Finding] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)

    error: str | None = None

    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_seconds: float | None = None

    @property
    def blocking_findings(self) -> list[Finding]:
        return [f for f in self.findings if f.is_blocking]

    @property
    def by_severity(self) -> dict[str, int]:
        out = {s.value: 0 for s in Severity}

        for f in self.findings:
            out[f.severity.value] += 1

        return out