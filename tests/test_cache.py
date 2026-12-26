"""Tests for poppyctl.cache."""

import json
import os
import stat
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from poppyctl.cache import SnapshotCache
from poppyctl.models import ValidationError


class TestSnapshotCache(unittest.TestCase):
    def test_save_and_get_round_trip_with_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SnapshotCache(tmp)
            saved = cache.save("calendar", {"events": [{"summary": "Team Sync"}]})
            self.assertEqual(saved["source"], "calendar")
            self.assertIn("saved_at", saved)
            self.assertEqual(saved["data"], {"events": [{"summary": "Team Sync"}]})

            cache_file = Path(tmp) / "cache_calendar.json"
            self.assertTrue(cache_file.exists())
            mode = stat.S_IMODE(os.stat(cache_file).st_mode)
            self.assertEqual(mode, 0o600)

            got = cache.get("calendar", max_age_hours=24.0)
            self.assertTrue(got["found"])
            self.assertFalse(got["stale"])
            self.assertIsNotNone(got["age_minutes"])
            self.assertGreaterEqual(got["age_minutes"], 0.0)
            self.assertEqual(got["saved_at"], saved["saved_at"])
            self.assertEqual(got["data"], {"events": [{"summary": "Team Sync"}]})

    def test_save_redacts_nested_pii_and_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SnapshotCache(tmp)
            token = "ya" + "29.dummy-oauth-token-123456"
            payload = {
                "events": [
                    {
                        "summary": "Call with alice@example.com",
                        "notes": f"Auth {token}",
                        "attendees": ["bob@example.org"],
                    }
                ]
            }
            saved = cache.save("calendar", payload)
            serialized = json.dumps(saved)
            self.assertNotIn("alice@example.com", serialized)
            self.assertNotIn("bob@example.org", serialized)
            self.assertNotIn(token, serialized)
            self.assertIn("[REDACTED_EMAIL]", serialized)
            self.assertIn("[REDACTED_TOKEN]", serialized)

    def test_get_cache_miss_returns_structured_dict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SnapshotCache(tmp)
            got = cache.get("calendar")
            self.assertEqual(
                got,
                {
                    "source": "calendar",
                    "found": False,
                    "stale": False,
                    "age_minutes": None,
                    "saved_at": None,
                    "data": None,
                },
            )

    def test_staleness_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SnapshotCache(tmp)
            old_ts = (datetime.now(timezone.utc) - timedelta(hours=26)).isoformat()
            cache_file = Path(tmp) / "cache_calendar.json"
            cache_file.write_text(
                json.dumps({"source": "calendar", "saved_at": old_ts, "data": {"events": []}}),
                encoding="utf-8",
            )
            got = cache.get("calendar", max_age_hours=24.0)
            self.assertTrue(got["found"])
            self.assertTrue(got["stale"])
            self.assertGreater(got["age_minutes"], 24.0 * 60.0)

            got_fresh = cache.get("calendar", max_age_hours=48.0)
            self.assertTrue(got_fresh["found"])
            self.assertFalse(got_fresh["stale"])

    def test_invalid_source_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = SnapshotCache(tmp)
            for bad in ("", "../secret", "Calendar", "a/b", "bad source"):
                with self.subTest(source=bad):
                    with self.assertRaises(ValidationError):
                        cache.save(bad, {"ok": True})
                    with self.assertRaises(ValidationError):
                        cache.get(bad)


if __name__ == "__main__":
    unittest.main()
