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
Runs local health checks on the environment, database, and redactor. Pass `--probe-url <URL>` (or set `POPPY_CONNECTOR_HEALTH_URL`) to perform an opt-in HTTP health probe against the connector bridge.

```bash
.venv/bin/poppyctl doctor --json
.venv/bin/poppyctl doctor --probe-url <URL> --json
```

### `cache`
Saves or retrieves a PII-redacted local snapshot cache (`<data_dir>/cache_<source>.json`, `0o600` permissions) so digests can fall back to last-known data during transient HTTP 502/503 outages.

```bash
.venv/bin/poppyctl cache save --source calendar --data '<json>'
.venv/bin/poppyctl cache get --source calendar --max-age-hours 24 --json
```
