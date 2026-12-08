# SKILL.md — poppyctl

Use `.venv/bin/poppyctl` to manage diagnostics and session state.

## Commands

### `report-error`
Categorizes a tool failure, redacts PII, persists it to the Diagnostic Store, and outputs a structured report.

```bash
.venv/bin/poppyctl report-error --json --tool <tool_name> --message "<error_message>"
```

### `status`
Displays current Session State and recent Diagnostic Reports.

```bash
.venv/bin/poppyctl status
```

### `doctor`
Runs local health checks on the environment, database, and redactor.

```bash
.venv/bin/poppyctl doctor
```
