# Ubiquitous Language

This document defines the core domain concepts used across Poppy and `poppyctl`.

## Diagnostic Report
A structured, PII-redacted record of a tool or system failure. Contains an `error_category`, `summary`, `hint`, `timestamp`, and a `copy_paste_report` block for rapid debugging.

## Error Category
A deterministic classification of a failure (e.g., `AUTH_EXPIRED`, `RATE_LIMITED`, `NETWORK_ERROR`, `INVALID_INPUT`, `TOOL_UNAVAILABLE`, `TOOL_FAILURE`, `UNKNOWN`) used to select the appropriate remediation hint.

## Session State
The current operational context of the assistant, including active tool connections, recent diagnostic events, and health check status.

## PII Redactor
The sanitization component that strips personal email addresses, API keys, OAuth tokens, bearer secrets, and sensitive case/dispute identifiers before any data is logged, stored, or displayed.

## Fail-Fast Guardrail
An operational rule requiring the assistant to halt normal execution immediately upon a tool failure, invoke `<POPPY_DIR>/.venv/bin/poppyctl report-error --json`, and surface the redacted diagnostic report rather than retrying blindly or fabricating results.

## Diagnostic Store
The local, git-ignored persistence layer (stored under `data/`) that records redacted Diagnostic Reports and Session State for troubleshooting.
