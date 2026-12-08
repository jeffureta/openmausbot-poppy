"""Tests for poppyctl.diagnostics."""

import os
import stat
import tempfile
import unittest
from pathlib import Path

from poppyctl.diagnostics import (
    DiagnosticStore,
    build_tool_error_report,
    classify_error,
    get_status,
    run_doctor,
)


class TestClassifyError(unittest.TestCase):
    def test_classifies_auth_error(self) -> None:
        category, hint = classify_error("401", "OAuth token expired for Gmail")
        self.assertEqual(category, "auth")
        self.assertIn("re-authenticate", hint.lower())

    def test_classifies_rate_limit_error(self) -> None:
        category, hint = classify_error("429", "Quota exceeded for Calendar API")
        self.assertEqual(category, "rate_limit")
        self.assertIn("retry", hint.lower())

    def test_classifies_connection_error(self) -> None:
        category, hint = classify_error("ECONNREFUSED", "Composio MCP bridge unreachable")
        self.assertEqual(category, "connection")
        self.assertTrue(len(hint) > 0)

    def test_classifies_permission_error(self) -> None:
        category, hint = classify_error("403", "Insufficient scopes for gmail.send")
        self.assertEqual(category, "permission")
        self.assertIn("scope", hint.lower())

    def test_classifies_timeout_error(self) -> None:
        category, hint = classify_error("ETIMEDOUT", "Request timed out after 30000ms")
        self.assertEqual(category, "timeout")
        self.assertTrue(len(hint) > 0)

    def test_classifies_validation_error(self) -> None:
        category, hint = classify_error("400", "Invalid parameter: recipient_email")
        self.assertEqual(category, "validation")
        self.assertTrue(len(hint) > 0)

    def test_classifies_tool_execution_error(self) -> None:
        category, hint = classify_error("TOOL_ERROR", "GMAIL_SEND_EMAIL failed")
        self.assertEqual(category, "tool_execution")
        self.assertTrue(len(hint) > 0)

    def test_classifies_tool_unavailable_error(self) -> None:
        category, hint = classify_error(
            "TOOL_ERROR", "unknown tool: mcp_composio_gmail_search_emails"
        )
        self.assertEqual(category, "tool_unavailable")
        self.assertIn("fresh", hint.lower())
        self.assertIn("gmail_search_emails", hint)

        category2, _ = classify_error(
            "TOOL_ERROR",
            "Gmail and session search tools aren't available in this session",
        )
        self.assertEqual(category2, "tool_unavailable")

    def test_classifies_internal_fallback(self) -> None:
        category, hint = classify_error("UNKNOWN", "Something unexpected happened")
        self.assertEqual(category, "internal")
        self.assertTrue(len(hint) > 0)


class TestBuildToolErrorReport(unittest.TestCase):
    def test_builds_redacted_report_with_fenced_block(self) -> None:
        report = build_tool_error_report(
            tool="GMAIL_SEND_EMAIL",
            message="Failed sending to alice@example.com with Bearer secret_tok_123456",
            error_code="401",
            root_cause="Token expired",
            session_state="active",
            elapsed_ms=142,
        )
        self.assertEqual(report.tool, "GMAIL_SEND_EMAIL")
        self.assertEqual(report.category, "auth")
        self.assertNotIn("alice@example.com", report.message)
        self.assertNotIn("secret_tok_123456", report.message)
        self.assertIn("=== POPPY DIAGNOSTIC REPORT ===", report.copy_paste_report)
        self.assertIn("=== END POPPY DIAGNOSTIC REPORT ===", report.copy_paste_report)
        self.assertNotIn("alice@example.com", report.copy_paste_report)


class TestDiagnosticStore(unittest.TestCase):
    def test_append_read_recent_last_error_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = DiagnosticStore(tmp, max_entries=3)
            for i in range(5):
                rep = build_tool_error_report(
                    tool=f"TOOL_{i}",
                    message=f"Error {i}",
                    error_code="500",
                )
                store.append(rep)

            jsonl_path = Path(tmp) / "diagnostics.jsonl"
            self.assertTrue(jsonl_path.exists())
            mode = stat.S_IMODE(os.stat(jsonl_path).st_mode)
            self.assertEqual(mode, 0o600)

            recent = store.read_recent(limit=10)
            self.assertEqual(len(recent), 3)
            self.assertEqual(recent[0]["tool"], "TOOL_2")
            self.assertEqual(recent[-1]["tool"], "TOOL_4")

            last = store.last_error()
            self.assertIsNotNone(last)
            assert last is not None
            self.assertEqual(last["tool"], "TOOL_4")

    def test_run_doctor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = DiagnosticStore(tmp)
            store.append(
                build_tool_error_report(
                    tool="CALENDAR_LIST",
                    message="Rate limit exceeded",
                    error_code="429",
                )
            )
            full_diag = run_doctor(tmp, last_error_only=False)
            self.assertEqual(full_diag["status"], "degraded")
            self.assertEqual(full_diag["total_recorded"], 1)
            self.assertEqual(full_diag["last_error"]["tool"], "CALENDAR_LIST")

            last_only = run_doctor(tmp, last_error_only=True)
            self.assertIn("last_error", last_only)
            self.assertEqual(last_only["last_error"]["tool"], "CALENDAR_LIST")

    def test_get_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            healthy = get_status(tmp)
            self.assertEqual(healthy["status"], "healthy")
            self.assertEqual(healthy["total_recorded"], 0)
            self.assertIsNone(healthy["last_error"])
            self.assertEqual(healthy["recent_errors"], [])

            store = DiagnosticStore(tmp)
            store.append(
                build_tool_error_report(
                    tool="mcp_composio_gmail_search_emails",
                    message="unknown tool: mcp_composio_gmail_search_emails",
                    error_code="TOOL_ERROR",
                )
            )
            degraded = get_status(tmp, recent_limit=5)
            self.assertEqual(degraded["status"], "degraded")
            self.assertEqual(degraded["total_recorded"], 1)
            self.assertIsNotNone(degraded["last_error"])
            self.assertEqual(
                degraded["last_error"]["tool"], "mcp_composio_gmail_search_emails"
            )
            self.assertEqual(len(degraded["recent_errors"]), 1)


if __name__ == "__main__":
    unittest.main()
