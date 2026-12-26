"""Command-line interface for poppyctl."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

from poppyctl.cache import SnapshotCache
from poppyctl.diagnostics import DiagnosticStore, build_tool_error_report, run_doctor
from poppyctl.redactor import PiiRedactor


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="poppyctl",
        description="Poppy diagnostics, PII redaction, and error reporting CLI.",
    )
    parser.add_argument(
        "--data-dir",
        default=str(Path.cwd() / "data"),
        help="Directory for diagnostic logs (default: ./data)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # report-error
    report_p = subparsers.add_parser("report-error", help="Record a tool error report")
    report_p.add_argument("--tool", required=True, help="Tool name")
    report_p.add_argument("--message", required=True, help="Error message")
    report_p.add_argument("--error-code", default="TOOL_ERROR", help="Error code")
    report_p.add_argument("--root-cause", default="", help="Root cause description")
    report_p.add_argument("--session", default="unknown", help="Session state")
    report_p.add_argument("--elapsed-ms", type=int, default=0, help="Elapsed time in ms")

    # doctor
    doctor_p = subparsers.add_parser("doctor", help="Run diagnostic health check")
    doctor_p.add_argument(
        "--last-error",
        action="store_true",
        help="Only show the last recorded error",
    )
    doctor_p.add_argument(
        "--probe-url",
        default=os.environ.get("POPPY_CONNECTOR_HEALTH_URL"),
        help="Optional HTTP health URL to probe (default: $POPPY_CONNECTOR_HEALTH_URL)",
    )
    doctor_p.add_argument(
        "--timeout",
        type=float,
        default=3.0,
        help="Timeout in seconds for --probe-url (default: 3.0)",
    )

    # errors
    errors_p = subparsers.add_parser("errors", help="Inspect recorded errors")
    errors_sub = errors_p.add_subparsers(dest="errors_command", required=True)
    list_p = errors_sub.add_parser("list", help="List recent errors")
    list_p.add_argument("--limit", type=int, default=5, help="Max entries to return")
    errors_sub.add_parser("last", help="Show the most recent error")

    # redact
    redact_p = subparsers.add_parser("redact", help="Redact PII and secrets from text")
    redact_p.add_argument("--text", default=None, help="Text to redact (reads stdin if omitted)")

    # cache
    cache_p = subparsers.add_parser("cache", help="Save or retrieve redacted snapshot caches")
    cache_sub = cache_p.add_subparsers(dest="cache_command", required=True)
    cache_save_p = cache_sub.add_parser("save", help="Save a redacted JSON snapshot")
    cache_save_p.add_argument("--source", required=True, help="Source name (e.g. calendar)")
    cache_save_p.add_argument("--data", default=None, help="JSON payload string")
    cache_save_p.add_argument("--file", default=None, help="Path to JSON payload file")
    cache_get_p = cache_sub.add_parser("get", help="Retrieve a cached snapshot")
    cache_get_p.add_argument("--source", required=True, help="Source name (e.g. calendar)")
    cache_get_p.add_argument(
        "--max-age-hours",
        type=float,
        default=24.0,
        help="Age threshold in hours for staleness (default: 24.0)",
    )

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
        result = run_doctor(
            args.data_dir,
            last_error_only=args.last_error,
            probe_url=args.probe_url,
            probe_timeout=args.timeout,
        )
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

    if args.command == "cache":
        cache = SnapshotCache(args.data_dir)
        if args.cache_command == "save":
            if args.data is not None:
                raw_json = args.data
            elif args.file is not None:
                raw_json = Path(args.file).read_text(encoding="utf-8")
            else:
                raw_json = sys.stdin.read()
            payload = json.loads(raw_json)
            saved = cache.save(args.source, payload)
            _emit(saved, as_json=args.json_output)
            return 0
        if args.cache_command == "get":
            result = cache.get(args.source, max_age_hours=args.max_age_hours)
            _emit(result, as_json=args.json_output)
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
