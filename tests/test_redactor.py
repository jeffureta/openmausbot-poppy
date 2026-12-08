"""Tests for poppyctl.redactor."""

import unittest

from poppyctl.redactor import PiiRedactor


class TestPiiRedactor(unittest.TestCase):
    def setUp(self) -> None:
        self.redactor = PiiRedactor()

    def test_redacts_emails(self) -> None:
        text = "Contact alice.smith+work@example.com or bob@example.com for details."
        result = self.redactor.redact(text)
        self.assertNotIn("alice.smith+work@example.com", result)
        self.assertNotIn("bob@example.com", result)
        self.assertEqual(result.count("[REDACTED_EMAIL]"), 2)

    def test_redacts_oauth_bearer_and_jwt_tokens(self) -> None:
        jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
        text = f"Authorization: Bearer ya29.a0AfH6SMB_secret_token and jwt={jwt}"
        result = self.redactor.redact(text)
        self.assertNotIn("ya29.a0AfH6SMB_secret_token", result)
        self.assertNotIn(jwt, result)
        self.assertIn("[REDACTED_TOKEN]", result)

    def test_redacts_api_keys(self) -> None:
        g_key = "AI" + "zaSyDummyKey1234567890abcdef"
        text = f"Using key {g_key} and sk-proj-1234567890abcdef1234567890"
        result = self.redactor.redact(text)
        self.assertNotIn(g_key, result)
        self.assertNotIn("sk-proj-1234567890abcdef1234567890", result)
        self.assertEqual(result.count("[REDACTED_API_KEY]"), 2)

    def test_redacts_phone_numbers(self) -> None:
        text = "Call +44 20 7946 0958 or (415) 555-2671"
        result = self.redactor.redact(text)
        self.assertNotIn("7946 0958", result)
        self.assertNotIn("555-2671", result)
        self.assertEqual(result.count("[REDACTED_PHONE]"), 2)

    def test_redacts_dispute_case_ref_ids(self) -> None:
        text = "See case-12345678, dispute_id: DSP-998877, ref #REF-123456"
        result = self.redactor.redact(text)
        self.assertNotIn("12345678", result)
        self.assertNotIn("DSP-998877", result)
        self.assertNotIn("REF-123456", result)
        self.assertIn("[REDACTED_REF]", result)

    def test_redacts_card_and_account_numbers(self) -> None:
        text = "Card 4532-1234-5678-9012 and account 123456789012"
        result = self.redactor.redact(text)
        self.assertNotIn("4532-1234-5678-9012", result)
        self.assertNotIn("123456789012", result)
        self.assertEqual(result.count("[REDACTED_NUMBER]"), 2)

    def test_redacts_uk_postcodes(self) -> None:
        text = "Ship to SW1A 1AA or EC1A 1BB"
        result = self.redactor.redact(text)
        self.assertNotIn("SW1A 1AA", result)
        self.assertNotIn("EC1A 1BB", result)
        self.assertEqual(result.count("[REDACTED_POSTCODE]"), 2)

    def test_redacts_street_addresses(self) -> None:
        text = "Located at 221B Baker Street, London and 1600 Amphitheatre Parkway"
        result = self.redactor.redact(text)
        self.assertNotIn("221B Baker Street", result)
        self.assertNotIn("1600 Amphitheatre Parkway", result)
        self.assertEqual(result.count("[REDACTED_ADDRESS]"), 2)

    def test_redact_dict_recursive(self) -> None:
        payload = {
            "user": {"email": "test@example.com", "tags": ["case-123456", "ok"]},
            "nested": [{"token": "Bearer abcdef1234567890"}],
            "count": 3,
        }
        redacted = self.redactor.redact_dict(payload)
        self.assertEqual(redacted["user"]["email"], "[REDACTED_EMAIL]")
        self.assertEqual(redacted["user"]["tags"][0], "[REDACTED_REF]")
        self.assertEqual(redacted["user"]["tags"][1], "ok")
        self.assertIn("[REDACTED_TOKEN]", redacted["nested"][0]["token"])
        self.assertEqual(redacted["count"], 3)

    def test_redact_snippet_truncates_safely(self) -> None:
        long_text = "alice@example.com " + ("x" * 500)
        snippet = self.redactor.redact_snippet(long_text, max_len=400)
        self.assertLessEqual(len(snippet), 400)
        self.assertTrue(snippet.endswith("..."))
        self.assertNotIn("alice@example.com", snippet)


if __name__ == "__main__":
    unittest.main()
