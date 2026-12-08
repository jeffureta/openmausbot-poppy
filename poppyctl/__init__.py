"""Poppyctl: Diagnostics, PII redaction, and error reporting CLI."""

from poppyctl.models import (
    AuthError,
    ConnectionUnavailableError,
    DiagnosticReport,
    PermissionError_,
    PoppyError,
    RateLimitError,
    TimeoutError_,
    ToolExecutionError,
    ToolUnavailableError,
    ValidationError,
)

__all__ = [
    "PoppyError",
    "ConnectionUnavailableError",
    "AuthError",
    "RateLimitError",
    "PermissionError_",
    "TimeoutError_",
    "ValidationError",
    "ToolExecutionError",
    "ToolUnavailableError",
    "DiagnosticReport",
]
