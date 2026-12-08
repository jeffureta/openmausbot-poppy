"""Command-line interface for poppyctl."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

from poppyctl.diagnostics import (
    DiagnosticStore,
    build_tool_error_report,
    get_status,
    run_doctor,
)
from poppyctl.redactor import PiiRedactor


def _default_data_dir() -> str:
    """Resolve the default diagnostic data directory (env var or repo data/)."""
    return os.environ.get("POPPY_DATA_DIR") or str(
        Path(__file__).resolve().parent.parent / "data"
    )


def _shared_options_parser() -> argparse.ArgumentParser:
    """Create a parent parser so --data-dir and --json work after subcommands."""
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--data-dir",
        default=argparse.SUPPRESS,
        help="Directory for diagnostic logs (default: POPPY_DATA_DIR or repo data/)",
    )
    shared.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        default=argparse.SUPPRESS,
        help="Emit machine-readable JSON output",
    )
    return shared


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="poppyctl",
        description="Poppy diagnostics, PII redaction, and error reporting CLI.",
    )
    parser.add_argument(
        "--data-dir",
        default=_default_data_dir(),
        help="Directory for diagnostic logs (default: POPPY_DATA_DIR or repo data/)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        default=False,
        help="Emit machine-readable JSON output",
    )

    shared = _shared_options_parser()
    subparsers = parser.add_subparsers(dest="command", required=True)

    # report-error
    report_p = subparsers.add_parser(
        "report-error", parents=[shared], help="Record a tool error report"
    )
    report_p.add_argument("--tool", required=True, help="Tool name")
    report_p.add_argument("--message", required=True, help="Error message")
    report_p.add_argument("--error-code", default="TOOL_ERROR", help="Error code")
    report_p.add_argument("--root-cause", default="", help="Root cause description")
    report_p.add_argument("--session", default="unknown", help="Session state")
    report_p.add_argument("--elapsed-ms", type=int, default=0, help="Elapsed time in ms")

    # doctor
    doctor_p = subparsers.add_parser(
        "doctor", parents=[shared], help="Run diagnostic health check"
    )
    doctor_p.add_argument(
        "--last-error",
        action="store_true",
        help="Only show the last recorded error",
    )

    # status
    status_p = subparsers.add_parser(
        "status", parents=[shared], help="Show session diagnostic status and recent errors"
    )
    status_p.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Max recent errors to include (default: 5)",
    )

    # errors
    errors_p = subparsers.add_parser(
        "errors", parents=[shared], help="Inspect recorded errors"
    )
    errors_sub = errors_p.add_subparsers(dest="errors_command", required=True)
    list_p = errors_sub.add_parser("list", parents=[shared], help="List recent errors")
    list_p.add_argument("--limit", type=int, default=5, help="Max entries to return")
    errors_sub.add_parser("last", parents=[shared], help="Show the most recent error")

    # redact
    redact_p = subparsers.add_parser(
        "redact", parents=[shared], help="Redact PII and secrets from text"
    )
    redact_p.add_argument("--text", default=None, help="Text to redact (reads stdin if omitted)")

    return parser


def _emit(data: Any, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    elif isinstance(data, str):
        print(data)
    else:
        print(json.dumps(data, indent=2, ensure_ascii=False))


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "report-error":
        report = build_tool_error_report(
            tool=args.tool,
            message=args.message,
            error_code=args.error_code,
            root_cause=args.root_cause,
            session_state=args.session,
            elapsed_ms=args.elapsed_ms,
        )
        store = DiagnosticStore(args.data_dir)
        store.append(report)
        if args.json_output:
            _emit(report.to_dict(), as_json=True)
        else:
            print(report.copy_paste_report)
        return 0

    if args.command == "doctor":
        result = run_doctor(args.data_dir, last_error_only=args.last_error)
        _emit(result, as_json=args.json_output)
        return 0

    if args.command == "status":
        result = get_status(args.data_dir, recent_limit=args.limit)
        _emit(result, as_json=args.json_output)
        return 0

    if args.command == "errors":
        store = DiagnosticStore(args.data_dir)
        if args.errors_command == "list":
            _emit(store.read_recent(limit=args.limit), as_json=args.json_output)
            return 0
        if args.errors_command == "last":
            _emit(store.last_error(), as_json=args.json_output)
            return 0

    if args.command == "redact":
        raw_text = args.text if args.text is not None else sys.stdin.read()
        redacted = PiiRedactor().redact(raw_text)
        if args.json_output:
            _emit({"redacted": redacted}, as_json=True)
        else:
            print(redacted, end="" if raw_text.endswith("\n") and args.text is None else "\n")
        return 0

    return 1


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint with top-level redacted exception trap."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return _dispatch(args)
    except Exception as exc:
        report = build_tool_error_report(
            tool="poppyctl",
            message=str(exc),
            error_code=type(exc).__name__,
            root_cause="Unhandled CLI exception",
            session_state="cli",
        )
        print(json.dumps({"error": report.to_dict()}, indent=2, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
