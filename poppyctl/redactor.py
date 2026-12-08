"""Strict PII and secret redaction utilities."""

from __future__ import annotations

import re
from typing import Any


class PiiRedactor:
    """Redacts PII, credentials, tokens, and sensitive identifiers from text and dicts."""

    _RULES: tuple[tuple[re.Pattern[str], str], ...] = (
        # JWTs (three base64url segments)
        (
            re.compile(r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
            "[REDACTED_TOKEN]",
        ),
        # Bearer / OAuth tokens
        (
            re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}\b", re.IGNORECASE),
            "Bearer [REDACTED_TOKEN]",
        ),
        (
            re.compile(r"\bya29\.[A-Za-z0-9._-]+\b"),
            "[REDACTED_TOKEN]",
        ),
        # API keys (Google, OpenAI sk-..., GitHub, generic key=...)
        (
            re.compile(
                r"\b(?:" + "AI" + r"za[0-9A-Za-z_-]{20,}|sk-(?:proj-)?[0-9A-Za-z_-]{16,}|gh[po]_[0-9A-Za-z]{20,})\b"
            ),
            "[REDACTED_API_KEY]",
        ),
        # Emails
        (
            re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
            "[REDACTED_EMAIL]",
        ),
        # Dispute / case / ref IDs (e.g. case-12345678, DSP-998877, REF-123456)
        (
            re.compile(r"\b(?:case|dispute|ref|dsp)[-_#]?\s*[A-Za-z0-9]*\d{4,}\b", re.IGNORECASE),
            "[REDACTED_REF]",
        ),
        # UK postcodes
        (
            re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b", re.IGNORECASE),
            "[REDACTED_POSTCODE]",
        ),
        # Street addresses
        (
            re.compile(
                r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][A-Za-z0-9.'-]+\s+){1,4}"
                r"(?:Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|Parkway|Pkwy|Way|Close|Crescent)\b",
                re.IGNORECASE,
            ),
            "[REDACTED_ADDRESS]",
        ),
        # International phone numbers (starts with +)
        (
            re.compile(
                r"\+\d{1,3}[\s.-]?(?:\(\d{1,4}\)[\s.-]?|\d{1,4}[\s.-])\d{3,4}[\s.-]\d{3,4}\b"
            ),
            "[REDACTED_PHONE]",
        ),
        # Card / account numbers (12-19 digits, optionally grouped by spaces or dashes)
        (
            re.compile(r"\b(?:\d[ -]*?){12,19}\b"),
            "[REDACTED_NUMBER]",
        ),
        # Local phone numbers
        (
            re.compile(
                r"(?:\(\d{2,4}\)[\s.-]?|\b\d{2,4}[\s.-])\d{3,4}[\s.-]\d{3,4}\b"
            ),
            "[REDACTED_PHONE]",
        ),
    )

    def redact(self, text: str) -> str:
        """Redact all recognized PII and secret patterns from text."""
        if not text:
            return text
        result = text
        for pattern, replacement in self._RULES:
            result = pattern.sub(replacement, result)
        return result

    def redact_snippet(self, text: str, max_len: int = 400) -> str:
        """Redact text and truncate safely to at most max_len characters."""
        redacted = self.redact(text)
        if len(redacted) <= max_len:
            return redacted
        if max_len <= 3:
            return redacted[:max_len]
        return redacted[: max_len - 3] + "..."

    def redact_dict(self, data: Any) -> Any:
        """Recursively redact strings inside dicts, lists, and tuples."""
        if isinstance(data, str):
            return self.redact(data)
        if isinstance(data, dict):
            return {k: self.redact_dict(v) for k, v in data.items()}
        if isinstance(data, list):
            return [self.redact_dict(item) for item in data]
        if isinstance(data, tuple):
            return tuple(self.redact_dict(item) for item in data)
        return data
