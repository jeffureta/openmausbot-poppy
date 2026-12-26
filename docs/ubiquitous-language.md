# Ubiquitous Language

This document defines the core domain concepts used across Poppy and `poppyctl`.

## Diagnostic Report
A structured, PII-redacted record of a tool or system failure. Contains an `error_category`, `summary`, `hint`, `timestamp`, and a `copy_paste_report` block for rapid debugging.

## Error Category
A deterministic classification of a failure (e.g., `AUTH_EXPIRED`, `RATE_LIMITED`, `SERVICE_UNAVAILABLE`, `NETWORK_ERROR`, `INVALID_INPUT`, `TOOL_FAILURE`, `UNKNOWN`) used to select the appropriate remediation hint and `retryable` flag.

## Session State
The current operational context of the assistant, including active tool connections, recent diagnostic events, and health check status.

## PII Redactor
The sanitization component that strips personal email addresses, API keys, OAuth tokens, bearer secrets, and sensitive case/dispute identifiers before any data is logged, stored, or displayed.

## Fail-Fast Guardrail
An operational rule requiring the assistant to halt normal execution immediately upon a non-retryable tool failure, invoke `.venv/bin/poppyctl report-error --json`, and surface the redacted diagnostic report rather than retrying blindly or fabricating results.

## Graceful Partial Degradation
For multi-source routines (e.g., Morning Inbox Digest), if an upstream connector returns a transient `service_unavailable` (HTTP 502/503), Poppy retries once after a short backoff (10–15s), records the failure via `.venv/bin/poppyctl report-error --json`, and continues checking independent sources (e.g., Calendar) to deliver a partial digest alongside the diagnostic block.

## Diagnostic Store
The local, git-ignored persistence layer (stored under `data/`) that records redacted Diagnostic Reports and Session State for troubleshooting.

## Snapshot Cache
A local, PII-redacted JSON snapshot store (`<data_dir>/cache_<source>.json`, `0o600` permissions) managed via `poppyctl cache save|get --source <name>`. Captures the last-known good response for a source (e.g., `calendar`) along with `saved_at`, `age_minutes`, and `stale` metadata so multi-source digests can fall back gracefully during transient HTTP 502/503 outages.
