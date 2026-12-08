import os
import re
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_DIRS = {"data", ".venv", ".git", "__pycache__", ".pytest_cache"}
ALLOWED_EMAIL_DOMAINS = {"example.com", "example.org", "example.net", "test.local"}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")

SECRET_PREFIXES = (
    "sk_" + "live_",
    "AI" + "za",
    "ya" + "29.",
    "gh" + "p_",
    "eyJ" + "hbGci",
)

SENSITIVE_IDS = (
    "7713" + "1789",
    "D-10576" + "0679",
)

FORBIDDEN_ATTACHMENT_EXTS = {".pdf", ".html", ".eml"}


def iter_repo_files():
    """Yield all non-excluded files in the repository."""
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS and not d.endswith(".egg-info")]
        for filename in files:
            yield Path(root) / filename


class TestRepoHygiene(unittest.TestCase):
    def test_no_personal_emails(self):
        violations = []
        for path in iter_repo_files():
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for match in EMAIL_RE.finditer(content):
                domain = match.group(1).lower()
                if domain not in ALLOWED_EMAIL_DOMAINS:
                    violations.append(f"{path.relative_to(REPO_ROOT)}: {match.group(0)}")
        self.assertEqual(violations, [], f"Personal emails found: {violations}")

    def test_no_live_secret_prefixes(self):
        violations = []
        for path in iter_repo_files():
            rel = path.relative_to(REPO_ROOT).as_posix()
            if rel == "tests/test_redactor.py":
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for prefix in SECRET_PREFIXES:
                if prefix in content:
                    violations.append(f"{rel}: contains {prefix}")
        self.assertEqual(violations, [], f"Secret prefixes found: {violations}")

    def test_no_personal_case_or_dispute_numbers(self):
        violations = []
        for path in iter_repo_files():
            rel = path.relative_to(REPO_ROOT).as_posix()
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for sensitive_id in SENSITIVE_IDS:
                if sensitive_id in content:
                    violations.append(f"{rel}: contains {sensitive_id}")
        self.assertEqual(violations, [], f"Sensitive IDs found: {violations}")

    def test_no_attachments_outside_data_or_tracked_by_git(self):
        outside_data = []
        for path in iter_repo_files():
            if path.suffix.lower() in FORBIDDEN_ATTACHMENT_EXTS:
                outside_data.append(path.relative_to(REPO_ROOT).as_posix())
        self.assertEqual(outside_data, [], f"Forbidden attachment files outside data/: {outside_data}")

        if (REPO_ROOT / ".git").exists():
            res = subprocess.run(
                ["git", "ls-files"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            tracked_forbidden = [
                line for line in res.stdout.splitlines()
                if Path(line).suffix.lower() in FORBIDDEN_ATTACHMENT_EXTS
            ]
            self.assertEqual(tracked_forbidden, [], f"Tracked attachment files in git: {tracked_forbidden}")


if __name__ == "__main__":
    unittest.main()
