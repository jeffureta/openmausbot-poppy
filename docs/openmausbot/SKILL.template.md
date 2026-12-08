# SKILL.md — poppyctl

Use `<POPPY_DIR>/.venv/bin/poppyctl` to manage diagnostics and session state (e.g., `poppy/.venv/bin/poppyctl` when OpenMausBot's working directory is the parent workspace).

## Commands

### `report-error`
Categorizes a tool failure, redacts PII, persists it to the Diagnostic Store, and outputs a structured report.

```bash
<POPPY_DIR>/.venv/bin/poppyctl report-error --json --tool <tool_name> --message "<error_message>"
```

### `status`
Displays current Session State and recent Diagnostic Reports.

```bash
<POPPY_DIR>/.venv/bin/poppyctl status --json
```

### `doctor`
Runs local health checks on the environment, database, and redactor.

```bash
<POPPY_DIR>/.venv/bin/poppyctl doctor --json
```
