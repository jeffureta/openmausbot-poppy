"""Tests for poppyctl.cli."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from poppyctl.cli import main


class TestCli(unittest.TestCase):
    def test_report_error_and_errors_list_last(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([
                    "--data-dir", tmp, "--json",
                    "report-error",
                    "--tool", "GMAIL_SEND_EMAIL",
                    "--message", "Failed for alice@example.com",
                    "--error-code", "401",
                    "--root-cause", "Token expired",
                    "--session", "active",
                    "--elapsed-ms", "120",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["tool"], "GMAIL_SEND_EMAIL")
            self.assertEqual(payload["category"], "auth")
            self.assertNotIn("alice@example.com", payload["message"])

            buf_list = io.StringIO()
            with redirect_stdout(buf_list):
                rc = main(["--data-dir", tmp, "--json", "errors", "list", "--limit", "5"])
            self.assertEqual(rc, 0)
            items = json.loads(buf_list.getvalue())
            self.assertEqual(len(items), 1)

            buf_last = io.StringIO()
            with redirect_stdout(buf_last):
                rc = main(["--data-dir", tmp, "--json", "errors", "last"])
            self.assertEqual(rc, 0)
            last = json.loads(buf_last.getvalue())
            self.assertEqual(last["tool"], "GMAIL_SEND_EMAIL")

    def test_doctor_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--data-dir", tmp, "--json", "doctor"])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["status"], "healthy")

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc = main(["--data-dir", tmp, "--json", "doctor", "--last-error"])
            self.assertEqual(rc, 0)
            data2 = json.loads(buf2.getvalue())
            self.assertIsNone(data2["last_error"])

    def test_redact_text_and_stdin(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["redact", "--text", "Email bob@example.com"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().strip(), "Email [REDACTED_EMAIL]")

        buf_stdin = io.StringIO()
        g_key = "AI" + "zaSyDummyKey1234567890abcdef"
        with patch("sys.stdin", io.StringIO(f"Key {g_key}")):
            with redirect_stdout(buf_stdin):
                rc = main(["redact"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf_stdin.getvalue().strip(), "Key [REDACTED_API_KEY]")

    def test_top_level_exception_trap_emits_redacted_json_envelope(self) -> None:
        buf = io.StringIO()
        with patch("poppyctl.cli.run_doctor", side_effect=RuntimeError("Boom for alice@example.com")):
            with redirect_stdout(buf):
                rc = main(["doctor"])
        self.assertEqual(rc, 1)
        envelope = json.loads(buf.getvalue())
        self.assertIn("error", envelope)
        self.assertIn("=== POPPY DIAGNOSTIC REPORT ===", envelope["error"]["copy_paste_report"])
        self.assertNotIn("alice@example.com", envelope["error"]["message"])
        self.assertNotIn("alice@example.com", envelope["error"]["copy_paste_report"])

    def test_report_error_503_emits_service_unavailable_and_retryable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([
                    "--data-dir", tmp, "--json",
                    "report-error",
                    "--tool", "gmail_search_emails",
                    "--message", "connector service returned HTTP 503",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["category"], "service_unavailable")
            self.assertTrue(payload["retryable"])
            self.assertTrue(len(payload["root_cause"]) > 0)

    def test_doctor_probe_url_flag(self) -> None:
        import urllib.error

        err = urllib.error.HTTPError(
            url="https://connector.example.test/health",
            code=503,
            msg="Service Unavailable",
            hdrs=None,  # type: ignore[arg-type]
            fp=None,
        )
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with patch("urllib.request.urlopen", side_effect=err):
                with redirect_stdout(buf):
                    rc = main([
                        "--data-dir", tmp, "--json",
                        "doctor",
                        "--probe-url", "https://connector.example.test/health",
                    ])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["status"], "degraded")
            self.assertIn("connector_probe", data)
            self.assertEqual(data["connector_probe"]["status_code"], 503)

    def test_cache_save_and_get_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Cache miss exits 0 with found: false
            buf_miss = io.StringIO()
            with redirect_stdout(buf_miss):
                rc = main(["--data-dir", tmp, "--json", "cache", "get", "--source", "calendar"])
            self.assertEqual(rc, 0)
            miss = json.loads(buf_miss.getvalue())
            self.assertFalse(miss["found"])
            self.assertFalse(miss["stale"])

            # Save redacted JSON payload
            buf_save = io.StringIO()
            with redirect_stdout(buf_save):
                rc = main([
                    "--data-dir", tmp, "--json",
                    "cache", "save",
                    "--source", "calendar",
                    "--data", json.dumps({"events": [{"summary": "Sync with alice@example.com"}]}),
                ])
            self.assertEqual(rc, 0)
            saved = json.loads(buf_save.getvalue())
            self.assertEqual(saved["source"], "calendar")
            self.assertNotIn("alice@example.com", json.dumps(saved))

            # Cache hit within default 24h
            buf_hit = io.StringIO()
            with redirect_stdout(buf_hit):
                rc = main(["--data-dir", tmp, "--json", "cache", "get", "--source", "calendar"])
            self.assertEqual(rc, 0)
            hit = json.loads(buf_hit.getvalue())
            self.assertTrue(hit["found"])
            self.assertFalse(hit["stale"])
            self.assertEqual(hit["data"]["events"][0]["summary"], "Sync with [REDACTED_EMAIL]")

            # Cache hit with --max-age-hours -1 forces stale: true
            buf_stale = io.StringIO()
            with redirect_stdout(buf_stale):
                rc = main([
                    "--data-dir", tmp, "--json",
                    "cache", "get",
                    "--source", "calendar",
                    "--max-age-hours", "-1",
                ])
            self.assertEqual(rc, 0)
            stale = json.loads(buf_stale.getvalue())
            self.assertTrue(stale["found"])
            self.assertTrue(stale["stale"])


if __name__ == "__main__":
    unittest.main()
