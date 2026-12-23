"""Error classification, diagnostic report builder, JSONL store, and doctor checks."""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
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
        "service_unavailable",
        (
            "503",
            "502",
            "service unavailable",
            "bad gateway",
            "upstream unavailable",
            "connector service returned http 503",
            "connector service returned http 502",
        ),
        "Upstream connector service is temporarily unavailable (HTTP 502/503). Retry once after a short backoff (10-15s); if persistent, continue with independent sources and check connector health via poppyctl doctor --probe-url.",
    ),
    (
        "connection",
        ("econnrefused", "connection", "unreachable", "dns", "network", "socket"),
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
        "tool_execution",
        ("tool_error", "tool_execution", "execution failed", "gmail_", "calendar_"),
        "Inspect the tool parameters and upstream service status, then retry.",
    ),
)

_INTERNAL_HINT = "Inspect the diagnostic report and logs; if persistent, report to maintainers."

_RETRYABLE_CATEGORIES: frozenset[str] = frozenset(
    {"service_unavailable", "rate_limit", "timeout", "connection"}
)

_DEFAULT_ROOT_CAUSES: dict[str, str] = {
    "service_unavailable": "Upstream connector service returned a transient outage (HTTP 502/503).",
    "connection": "Unable to establish a network connection to the connector or MCP bridge.",
    "rate_limit": "Upstream API rate limit or quota exceeded.",
    "timeout": "Upstream request exceeded the configured timeout.",
    "auth": "Authentication credentials expired or were rejected.",
    "permission": "Account lacks required OAuth scopes or permissions.",
    "validation": "Tool arguments or payload failed validation.",
    "tool_execution": "Upstream tool execution returned an error.",
}


def is_retryable_category(category: str) -> bool:
    """Return True if failures in this category are typically transient and retryable."""
    return category in _RETRYABLE_CATEGORIES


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
        f"retryable: {'true' if report.retryable else 'false'}",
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
    retryable = is_retryable_category(category)
    inferred_root_cause = root_cause or _DEFAULT_ROOT_CAUSES.get(category, "")
    redacted_message = _REDACTOR.redact_snippet(message, max_len=400)
    redacted_root_cause = (
        _REDACTOR.redact_snippet(inferred_root_cause, max_len=400)
        if inferred_root_cause
        else ""
    )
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
        retryable=retryable,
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


def probe_connector(url: str, timeout: float = 3.0) -> dict[str, Any]:
    """Perform a lightweight stdlib HTTP health probe against a connector URL."""
    start = time.monotonic()
    redacted_url = _REDACTOR.redact_snippet(url, max_len=200)
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status_code = getattr(resp, "status", None)
            elapsed = int((time.monotonic() - start) * 1000)
            reachable = status_code is None or status_code < 500
            return {
                "url": redacted_url,
                "reachable": reachable,
                "status_code": status_code,
                "latency_ms": elapsed,
                "error": None if reachable else f"HTTP {status_code}",
            }
    except urllib.error.HTTPError as exc:
        elapsed = int((time.monotonic() - start) * 1000)
        return {
            "url": redacted_url,
            "reachable": False,
            "status_code": exc.code,
            "latency_ms": elapsed,
            "error": f"HTTP {exc.code}: {exc.reason}",
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        elapsed = int((time.monotonic() - start) * 1000)
        return {
            "url": redacted_url,
            "reachable": False,
            "status_code": None,
            "latency_ms": elapsed,
            "error": _REDACTOR.redact_snippet(str(exc), max_len=200),
        }


def run_doctor(
    data_dir: str | Path,
    last_error_only: bool = False,
    probe_url: str | None = None,
    probe_timeout: float = 3.0,
) -> dict[str, Any]:
    """Run diagnostic health check on the local Poppy data directory."""
    store = DiagnosticStore(data_dir)
    last = store.last_error()
    if last_error_only:
        return {
            "status": "degraded" if last else "healthy",
            "last_error": last,
        }
    recent = store.read_recent(limit=store.max_entries)
    probe_result: dict[str, Any] | None = None
    if probe_url:
        probe_result = probe_connector(probe_url, timeout=probe_timeout)
    is_degraded = bool(last) or (probe_result is not None and not probe_result["reachable"])
    result: dict[str, Any] = {
        "status": "degraded" if is_degraded else "healthy",
        "python_version": sys.version.split()[0],
        "data_dir": str(Path(data_dir)),
        "diagnostics_file": str(store.file_path),
        "total_recorded": len(recent),
        "last_error": last,
    }
    if probe_result is not None:
        result["connector_probe"] = probe_result
    return result
