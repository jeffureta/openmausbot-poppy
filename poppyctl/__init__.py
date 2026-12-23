"""Poppyctl: Diagnostics, PII redaction, and error reporting CLI."""

from poppyctl.models import (
    AuthError,
    ConnectionUnavailableError,
    DiagnosticReport,
    PermissionError_,
    PoppyError,
    RateLimitError,
    ServiceUnavailableError,
    TimeoutError_,
    ToolExecutionError,
    ValidationError,
)

__all__ = [
    "PoppyError",
    "ServiceUnavailableError",
    "ConnectionUnavailableError",
    "AuthError",
    "RateLimitError",
    "PermissionError_",
    "TimeoutError_",
    "ValidationError",
    "ToolExecutionError",
    "DiagnosticReport",
]
