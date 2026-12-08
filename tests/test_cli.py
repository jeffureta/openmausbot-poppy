"""Tests for poppyctl.cli."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import poppyctl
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

    def test_json_and_data_dir_accepted_after_subcommand(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([
                    "report-error",
                    "--json",
                    "--data-dir", tmp,
                    "--tool", "mcp_composio_gmail_search_emails",
                    "--message", "unknown tool: mcp_composio_gmail_search_emails",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["category"], "tool_unavailable")
            self.assertTrue((Path(tmp) / "diagnostics.jsonl").exists())

            buf_doc = io.StringIO()
            with redirect_stdout(buf_doc):
                rc = main(["doctor", "--json", "--data-dir", tmp])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf_doc.getvalue())["status"], "degraded")

            buf_status = io.StringIO()
            with redirect_stdout(buf_status):
                rc = main(["status", "--json", "--data-dir", tmp])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(buf_status.getvalue())["total_recorded"], 1)

    def test_default_data_dir_resolves_to_repo_even_from_external_cwd(self) -> None:
        expected_repo_data = str(Path(poppyctl.__file__).resolve().parent.parent / "data")
        orig_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                with patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("POPPY_DATA_DIR", None)
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        rc = main(["--json", "doctor"])
                    self.assertEqual(rc, 0)
                    self.assertEqual(json.loads(buf.getvalue())["data_dir"], expected_repo_data)

                with patch.dict(os.environ, {"POPPY_DATA_DIR": tmp}):
                    buf_env = io.StringIO()
                    with redirect_stdout(buf_env):
                        rc = main(["--json", "doctor"])
                    self.assertEqual(rc, 0)
                    self.assertEqual(json.loads(buf_env.getvalue())["data_dir"], tmp)
            finally:
                os.chdir(orig_cwd)

    def test_status_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--data-dir", tmp, "--json", "status"])
            self.assertEqual(rc, 0)
            healthy = json.loads(buf.getvalue())
            self.assertEqual(healthy["status"], "healthy")
            self.assertEqual(healthy["recent_errors"], [])

            with redirect_stdout(io.StringIO()):
                main([
                    "report-error",
                    "--data-dir", tmp,
                    "--tool", "gmail_search_emails",
                    "--message", "401 unauthorized",
                ])

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc = main(["--data-dir", tmp, "--json", "status", "--limit", "3"])
            self.assertEqual(rc, 0)
            degraded = json.loads(buf2.getvalue())
            self.assertEqual(degraded["status"], "degraded")
            self.assertEqual(len(degraded["recent_errors"]), 1)


if __name__ == "__main__":
    unittest.main()
