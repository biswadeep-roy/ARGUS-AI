"""Schemas describing individual code-review findings."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class Severity(str, Enum):
    """5-level severity rubric used across agents.

    Findings with ``CRITICAL`` or ``HIGH`` cause the synthesizer to post a
    ``REQUEST_CHANGES`` GitHub review; ``MEDIUM`` and ``LOW`` are comments;
    ``NIT`` are informational.
    """

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NIT = "nit"


class FindingCategory(str, Enum):
    SECURITY = "security"
    BUG = "bug"
    CORRECTNESS = "correctness"
    PERFORMANCE = "performance"
    STYLE = "style"
    COMPLEXITY = "complexity"
    TESTS = "tests"
    DEPENDENCY = "dependency"
    SECRET = "secret"
    DOCUMENTATION = "documentation"


class Finding(BaseModel):
    """A single, line-precise review finding."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "file_path": "src/app/db.py",
                "line_start": 42,
                "line_end": 42,
                "severity": "high",
                "category": "security",
                "title": "Possible SQL injection via string-formatted query",
                "message": (
                    "The query is built using an f-string with user input. "
                    "Use a parameterised query: "
                    "cur.execute('SELECT * FROM users WHERE id = %s', (user_id,))"
                ),
                "rule_id": "python.lang.security.audit.formatted-sql-query",
                "tool": "semgrep",
                "suggested_patch": None,
                "confidence": 0.9,
            }
        }
    )

    file_path: str = Field(..., min_length=1, max_length=500)
    line_start: int = Field(..., ge=1)
    line_end: int = Field(..., ge=1)

    severity: Severity
    category: FindingCategory

    title: str = Field(..., min_length=3, max_length=200)
    message: str = Field(..., min_length=1, max_length=4000)

    rule_id: str | None = Field(None, max_length=200)
    tool: str = Field(..., min_length=1, max_length=50)
    suggested_patch: str | None = Field(None, max_length=8000)

    confidence: float = Field(0.8, ge=0.0, le=1.0)

    @property
    def is_blocking(self) -> bool:
        """Whether this finding should trigger a REQUEST_CHANGES review."""
        return self.severity in (Severity.CRITICAL, Severity.HIGH)