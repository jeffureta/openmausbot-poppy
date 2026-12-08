# Poppy

Poppy is a sanitized, fail-fast diagnostic and personal assistant CLI (`poppyctl`) wired for OpenMausBot. It provides strict PII redaction, deterministic error categorization, and copy-pasteable diagnostic reports for Composio, Gmail, and Calendar tool failures.

## Features

- **`poppyctl` CLI**: Manage diagnostic reports, session state, and health checks.
- **Strict PII Redaction**: Automatically redacts emails, tokens, secrets, and sensitive identifiers before persisting or displaying reports.
- **Fail-Fast Guardrails**: Detects tool failures early and surfaces actionable hints and copy-pasteable diagnostic blocks.
- **OpenMausBot Wiring**: Includes sanitized templates for `SOUL.md`, `SKILL.md`, and `routines.json`.

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Usage

```bash
# Report an error in JSON format
.venv/bin/poppyctl report-error --json --tool gmail --message "Token expired"

# Check system status
.venv/bin/poppyctl status
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
