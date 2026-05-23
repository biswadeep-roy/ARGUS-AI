"""Custom exception hierarchy."""

from __future__ import annotations


class ArgusError(Exception):
    """Base class for application-defined errors."""

    status_code: int = 500
    code: str = "internal_error"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
    ) -> None:
        super().__init__(message or self.__class__.__name__)

        if code is not None:
            self.code = code


class ConfigurationError(ArgusError):
    status_code = 500
    code = "configuration_error"


class AuthenticationError(ArgusError):
    status_code = 401
    code = "authentication_failed"


class AuthorizationError(ArgusError):
    status_code = 403
    code = "forbidden"


class NotFoundError(ArgusError):
    status_code = 404
    code = "not_found"


class WebhookVerificationError(ArgusError):
    """Raised when a GitHub webhook fails signature verification."""

    status_code = 401
    code = "webhook_signature_invalid"


class GitHubAPIError(ArgusError):
    """Raised when a call to the GitHub API fails."""

    status_code = 502
    code = "github_api_error"


class ReviewExecutionError(ArgusError):
    """Raised when the review crew fails."""

    status_code = 500
    code = "review_execution_failed"


class StaticAnalysisError(ArgusError):
    """Raised when a static analysis tool fails to run."""

    status_code = 500
    code = "static_analysis_error"