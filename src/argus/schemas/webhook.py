"""Minimal models for the GitHub webhook payloads we care about.

We intentionally only pluck the fields needed to trigger a review — the full
payload is large and changes across event types. Anything extra is ignored.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Repo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    full_name: str
    default_branch: str | None = None


class _Installation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int


class _PRRef(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sha: str
    ref: str


class _PR(BaseModel):
    model_config = ConfigDict(extra="ignore")

    number: int
    state: str
    draft: bool = False

    title: str
    user: dict = Field(default_factory=dict)

    head: _PRRef
    base: _PRRef


class PullRequestEvent(BaseModel):
    """A `pull_request` webhook event we care about (opened/synchronize/reopened)."""

    model_config = ConfigDict(extra="ignore")

    action: Literal[
        "opened",
        "synchronize",
        "reopened",
        "edited",
        "closed",
        "labeled",
        "unlabeled",
        "ready_for_review",
        "converted_to_draft",
        "assigned",
        "unassigned",
        "review_requested",
        "review_request_removed",
    ]

    pull_request: _PR
    repository: _Repo
    installation: _Installation | None = None

    @property
    def should_review(self) -> bool:
        """Whether this event should trigger a fresh review."""
        if self.action not in (
            "opened",
            "synchronize",
            "reopened",
            "ready_for_review",
        ):
            return False

        if self.pull_request.draft:
            return False

        if self.pull_request.state != "open":
            return False

        return True