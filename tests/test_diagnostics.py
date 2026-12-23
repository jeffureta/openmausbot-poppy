"""Tests for poppyctl.diagnostics."""

import os
import stat
import tempfile
import unittest
from pathlib import Path

from unittest.mock import MagicMock, patch
import urllib.error

from poppyctl.diagnostics import (
    DiagnosticStore,
    build_tool_error_report,
    classify_error,
    is_retryable_category,
    probe_connector,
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

    def test_classifies_service_unavailable_503_and_502(self) -> None:
        category, hint = classify_error(
            "TOOL_ERROR", "connector service returned HTTP 503"
        )
        self.assertEqual(category, "service_unavailable")
        self.assertIn("temporarily unavailable", hint.lower())
        self.assertIn("backoff", hint.lower())

        category2, _ = classify_error("502", "Bad Gateway from upstream connector")
        self.assertEqual(category2, "service_unavailable")

    def test_is_retryable_category(self) -> None:
        self.assertTrue(is_retryable_category("service_unavailable"))
        self.assertTrue(is_retryable_category("rate_limit"))
        self.assertTrue(is_retryable_category("timeout"))
        self.assertTrue(is_retryable_category("connection"))
        self.assertFalse(is_retryable_category("auth"))
        self.assertFalse(is_retryable_category("permission"))
        self.assertFalse(is_retryable_category("validation"))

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

    def test_503_report_sets_retryable_and_infers_root_cause(self) -> None:
        report = build_tool_error_report(
            tool="gmail_search_emails",
            message="connector service returned HTTP 503",
            error_code="TOOL_ERROR",
        )
        self.assertEqual(report.category, "service_unavailable")
        self.assertTrue(report.retryable)
        self.assertTrue(len(report.root_cause) > 0)
        self.assertIn("retryable: true", report.copy_paste_report)

    def test_auth_report_is_not_retryable(self) -> None:
        report = build_tool_error_report(
            tool="gmail_search_emails",
            message="401 unauthorized",
            error_code="401",
        )
        self.assertEqual(report.category, "auth")
        self.assertFalse(report.retryable)
        self.assertIn("retryable: false", report.copy_paste_report)


class TestProbeConnector(unittest.TestCase):
    def test_probe_connector_healthy_200(self) -> None:
        resp = MagicMock()
        resp.status = 200
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        with patch("urllib.request.urlopen", return_value=resp):
            result = probe_connector("https://connector.example.test/health", timeout=2.0)
        self.assertTrue(result["reachable"])
        self.assertEqual(result["status_code"], 200)
        self.assertIsNone(result["error"])
        self.assertIsInstance(result["latency_ms"], int)

    def test_probe_connector_http_503(self) -> None:
        err = urllib.error.HTTPError(
            url="https://connector.example.test/health",
            code=503,
            msg="Service Unavailable",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with patch("urllib.request.urlopen", side_effect=err):
            result = probe_connector("https://connector.example.test/health", timeout=2.0)
        self.assertFalse(result["reachable"])
        self.assertEqual(result["status_code"], 503)
        self.assertIn("503", result["error"] or "")

    def test_probe_connector_url_error(self) -> None:
        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("timed out")):
            result = probe_connector("https://connector.example.test/health", timeout=2.0)
        self.assertFalse(result["reachable"])
        self.assertIsNone(result["status_code"])
        self.assertIn("timed out", result["error"] or "")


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

    def test_run_doctor_with_probe_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            err = urllib.error.HTTPError(
                url="https://connector.example.test/health",
                code=503,
                msg="Service Unavailable",
                hdrs=None,  # type: ignore[arg-type]
                fp=None,
            )
            with patch("urllib.request.urlopen", side_effect=err):
                diag = run_doctor(tmp, probe_url="https://connector.example.test/health")
            self.assertEqual(diag["status"], "degraded")
            self.assertIn("connector_probe", diag)
            self.assertFalse(diag["connector_probe"]["reachable"])
            self.assertEqual(diag["connector_probe"]["status_code"], 503)


if __name__ == "__main__":
    unittest.main()
