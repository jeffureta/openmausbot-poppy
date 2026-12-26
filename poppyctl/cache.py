"""Local, PII-redacted snapshot cache for transient connector outages."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from poppyctl.models import ValidationError
from poppyctl.redactor import PiiRedactor

_SOURCE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_REDACTOR = PiiRedactor()


class SnapshotCache:
    """Stores redacted JSON snapshots per source under `<data_dir>/cache_<source>.json`."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)

    def _validate_source(self, source: str) -> str:
        if not isinstance(source, str) or not _SOURCE_RE.fullmatch(source):
            raise ValidationError(
                f"Invalid cache source name: {source!r}. Must match ^[a-z0-9][a-z0-9_-]{{0,63}}$."
            )
        return source

    def _path_for(self, source: str) -> Path:
        validated = self._validate_source(source)
        return self.data_dir / f"cache_{validated}.json"

    def save(self, source: str, payload: Any) -> dict[str, Any]:
        """Redact and persist a snapshot for `source` with 0o600 permissions."""
        path = self._path_for(source)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        redacted_payload = _REDACTOR.redact_dict(payload)
        envelope: dict[str, Any] = {
            "source": source,
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "data": redacted_payload,
        }
        path.write_text(json.dumps(envelope, indent=2, ensure_ascii=False), encoding="utf-8")
        os.chmod(path, 0o600)
        return envelope

    def get(self, source: str, max_age_hours: float = 24.0) -> dict[str, Any]:
        """Load the cached snapshot for `source` and compute staleness metadata."""
        path = self._path_for(source)
        if not path.exists():
            return {
                "source": source,
                "found": False,
                "stale": False,
                "age_minutes": None,
                "saved_at": None,
                "data": None,
            }
        envelope = json.loads(path.read_text(encoding="utf-8"))
        saved_at = envelope.get("saved_at")
        age_minutes: float | None = None
        stale = False
        if isinstance(saved_at, str) and saved_at:
            parsed = datetime.fromisoformat(saved_at)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            delta_minutes = max(0.0, (datetime.now(timezone.utc) - parsed).total_seconds() / 60.0)
            age_minutes = round(delta_minutes, 1)
            stale = age_minutes > (max_age_hours * 60.0)
        return {
            "source": source,
            "found": True,
            "stale": stale,
            "age_minutes": age_minutes,
            "saved_at": saved_at,
            "data": envelope.get("data"),
        }
