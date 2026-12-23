"""Typed error hierarchy and diagnostic report models for poppyctl."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


class PoppyError(Exception):
    """Base exception for all Poppy errors."""

    category: str = "internal"
    default_code: str = "POPPY_INTERNAL_ERROR"

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        root_cause: str = "",
        hint: str = "",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code or self.default_code
        self.root_cause = root_cause
        self.hint = hint


class ServiceUnavailableError(PoppyError):
    """Raised when an upstream connector service returns HTTP 502/503."""

    category = "service_unavailable"
    default_code = "SERVICE_UNAVAILABLE"


class ConnectionUnavailableError(PoppyError):
    """Raised when an upstream connection or MCP/Composio bridge is unavailable."""

    category = "connection"
    default_code = "CONNECTION_UNAVAILABLE"


class AuthError(PoppyError):
    """Raised when authentication or OAuth credentials fail or expire."""

    category = "auth"
    default_code = "AUTH_FAILED"


class RateLimitError(PoppyError):
    """Raised when an API rate limit or quota is exceeded."""

    category = "rate_limit"
    default_code = "RATE_LIMIT_EXCEEDED"


class PermissionError_(PoppyError):
    """Raised when an operation is denied due to insufficient permissions or scopes."""

    category = "permission"
    default_code = "PERMISSION_DENIED"


class TimeoutError_(PoppyError):
    """Raised when an operation or tool call times out."""

    category = "timeout"
    default_code = "TIMEOUT"


class ValidationError(PoppyError):
    """Raised when input arguments or payloads fail validation."""

    category = "validation"
    default_code = "VALIDATION_ERROR"


class ToolExecutionError(PoppyError):
    """Raised when a tool execution fails."""

    category = "tool_execution"
    default_code = "TOOL_EXECUTION_ERROR"


@dataclass
class DiagnosticReport:
    """Structured diagnostic report for a Poppy tool or CLI failure."""

    error_id: str
    timestamp: str
    tool: str
    error_code: str
    category: str
    session_state: str
    elapsed_ms: int
    message: str
    root_cause: str
    hint: str
    retryable: bool = False
    context: dict[str, Any] = field(default_factory=dict)
    copy_paste_report: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the diagnostic report to a plain dictionary."""
        return asdict(self)
