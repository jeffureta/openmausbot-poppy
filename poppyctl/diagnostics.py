"""Error classification, diagnostic report builder, JSONL store, and doctor checks."""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from poppyctl.models import DiagnosticReport
from poppyctl.redactor import PiiRedactor

_REDACTOR = PiiRedactor()

_CLASSIFICATION_RULES: tuple[tuple[str, tuple[str, ...], str], ...] = (
    (
        "auth",
        ("401", "auth", "oauth", "token expired", "unauthorized", "invalid_grant", "unauthenticated"),
        "Re-authenticate the affected Composio/Google account and verify OAuth credentials.",
    ),
    (
        "rate_limit",
        ("429", "rate limit", "ratelimit", "quota", "too many requests", "throttl"),
        "Wait and retry with exponential backoff, or check API quota limits.",
    ),
    (
        "permission",
        ("403", "permission", "forbidden", "insufficient", "scope", "access denied"),
        "Verify OAuth scopes and account permissions for this tool.",
    ),
    (
        "connection",
        ("econnrefused", "connection", "unreachable", "dns", "network", "socket", "502", "503"),
        "Check network connectivity and ensure the Composio/MCP bridge is running.",
    ),
    (
        "timeout",
        ("etimedout", "timeout", "timed out", "deadline", "504"),
        "Retry the operation or increase the tool timeout threshold.",
    ),
    (
        "validation",
        ("400", "422", "invalid", "validation", "missing required", "bad request", "schema"),
        "Check the tool arguments and payload schema before retrying.",
    ),
    (
        "tool_unavailable",
        (
            "unknown tool",
            "tool not available",
            "tools aren't available",
            "not mounted",
            "unmounted",
            "tool not found",
            "no such tool",
        ),
        "Start a fresh OpenMausBot task/thread to remount MCP tools, and use canonical tool names (e.g., gmail_search_emails, session_search) instead of legacy mcp_composio_* prefixes.",
    ),
    (
        "tool_execution",
        ("tool_error", "tool_execution", "execution failed", "gmail_", "calendar_"),
        "Inspect the tool parameters and upstream service status, then retry.",
    ),
)

_INTERNAL_HINT = "Inspect the diagnostic report and logs; if persistent, report to maintainers."


def classify_error(error_code: str, message: str) -> tuple[str, str]:
    """Classify an error into a category and return an actionable recovery hint."""
    haystack = f"{error_code} {message}".lower()
    for category, keywords, hint in _CLASSIFICATION_RULES:
        if any(kw in haystack for kw in keywords):
            return category, hint
    return "internal", _INTERNAL_HINT


def _format_copy_paste_report(report: DiagnosticReport) -> str:
    """Format the fenced copy-paste diagnostic block."""
    lines = [
        "=== POPPY DIAGNOSTIC REPORT ===",
        f"error_id: {report.error_id}",
        f"timestamp: {report.timestamp}",
        f"tool: {report.tool}",
        f"error_code: {report.error_code}",
        f"category: {report.category}",
        f"session_state: {report.session_state}",
        f"elapsed_ms: {report.elapsed_ms}",
        f"message: {report.message}",
        f"root_cause: {report.root_cause}",
        f"hint: {report.hint}",
        "=== END POPPY DIAGNOSTIC REPORT ===",
    ]
    return "\n".join(lines)


def build_tool_error_report(
    *,
    tool: str,
    message: str,
    error_code: str = "TOOL_ERROR",
    root_cause: str = "",
    session_state: str = "unknown",
    elapsed_ms: int = 0,
    context: dict[str, Any] | None = None,
) -> DiagnosticReport:
    """Build a redacted DiagnosticReport with a fenced copy-paste block."""
    category, hint = classify_error(error_code, message)
    redacted_message = _REDACTOR.redact_snippet(message, max_len=400)
    redacted_root_cause = _REDACTOR.redact_snippet(root_cause, max_len=400) if root_cause else ""
    redacted_context = _REDACTOR.redact_dict(context or {})

    report = DiagnosticReport(
        error_id=f"err_{uuid.uuid4().hex[:12]}",
        timestamp=datetime.now(timezone.utc).isoformat(),
        tool=tool,
        error_code=error_code,
        category=category,
        session_state=session_state,
        elapsed_ms=elapsed_ms,
        message=redacted_message,
        root_cause=redacted_root_cause,
        hint=hint,
        context=redacted_context,
    )
    report.copy_paste_report = _format_copy_paste_report(report)
    return report


class DiagnosticStore:
    """Bounded JSONL store for diagnostic reports with 0o600 permissions."""

    def __init__(self, data_dir: str | Path, max_entries: int = 50) -> None:
        self.data_dir = Path(data_dir)
        self.max_entries = max_entries
        self.file_path = self.data_dir / "diagnostics.jsonl"

    def _ensure_file(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            self.file_path.touch(mode=0o600)
        os.chmod(self.file_path, 0o600)

    def append(self, report: DiagnosticReport) -> None:
        """Append a diagnostic report, retaining at most max_entries."""
        self._ensure_file()
        entries = self.read_recent(limit=self.max_entries)
        entries.append(report.to_dict())
        if len(entries) > self.max_entries:
            entries = entries[-self.max_entries :]
        with self.file_path.open("w", encoding="utf-8") as fh:
            for entry in entries:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        os.chmod(self.file_path, 0o600)

    def read_recent(self, limit: int = 5) -> list[dict[str, Any]]:
        """Read up to `limit` most recent diagnostic entries."""
        if not self.file_path.exists():
            return []
        entries: list[dict[str, Any]] = []
        with self.file_path.open("r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped:
                    entries.append(json.loads(stripped))
        if limit <= 0:
            return []
        return entries[-limit:]

    def last_error(self) -> dict[str, Any] | None:
        """Return the most recent diagnostic entry, or None if empty."""
        recent = self.read_recent(limit=1)
        return recent[0] if recent else None


def run_doctor(data_dir: str | Path, last_error_only: bool = False) -> dict[str, Any]:
    """Run diagnostic health check on the local Poppy data directory."""
    store = DiagnosticStore(data_dir)
    last = store.last_error()
    if last_error_only:
        return {
            "status": "degraded" if last else "healthy",
            "last_error": last,
        }
    recent = store.read_recent(limit=store.max_entries)
    return {
        "status": "degraded" if last else "healthy",
        "python_version": sys.version.split()[0],
        "data_dir": str(Path(data_dir)),
        "diagnostics_file": str(store.file_path),
        "total_recorded": len(recent),
        "last_error": last,
    }


def get_status(data_dir: str | Path, recent_limit: int = 5) -> dict[str, Any]:
    """Return current session diagnostic status and recent errors."""
    store = DiagnosticStore(data_dir)
    last = store.last_error()
    all_entries = store.read_recent(limit=store.max_entries)
    recent = store.read_recent(limit=recent_limit)
    return {
        "status": "degraded" if last else "healthy",
        "data_dir": str(Path(data_dir)),
        "diagnostics_file": str(store.file_path),
        "total_recorded": len(all_entries),
        "last_error": last,
        "recent_errors": recent,
    }
