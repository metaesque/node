#!/usr/bin/env python3
"""Unit tests for mxy.node.SecretScrubber."""

import importlib
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[4]
PROJECTS_ROOT = PROJECT_ROOT.parent
for _cand in (
    PROJECT_ROOT / "lib" / "python",
    PROJECTS_ROOT / "core" / "lib" / "python",
):
    if _cand.is_dir() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))

from mxy import node  # noqa: E402  # SecretScrubber


class TestSecretScrubber(unittest.TestCase):
    """Verify deterministic secret redaction and executable normalization."""

    def test_redact_keys(self) -> None:
        """Scrub provider API keys, GitHub tokens, and AWS keys."""
        oa_key = "sk-proj-" + ("AbCdEf0123456789" * 2)
        gh_key = "ghp_" + ("9876543210ZyXwVu" * 2)
        res = node.SecretScrubber.redact(f"run {oa_key} {gh_key}")
        self.assertEqual(res["redacted_count"], 2)
        self.assertIn("api_key", res["categories"])
        self.assertFalse(oa_key in res["text"], res["text"])
        self.assertFalse(gh_key in res["text"], res["text"])
        self.assertTrue("[REDACTED:api_key]" in res["text"])

    def test_redact_auth(self) -> None:
        """Scrub Authorization headers, Bearer tokens, and URL credentials."""
        tok = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.body.sig"
        cmd = (
            f"curl -H 'Authorization: Bearer {tok}' "
            "https://alice:SuperSecret99@api.example.com/v1"
        )
        res = node.SecretScrubber.redact(cmd)
        self.assertEqual(res["redacted_count"], 2)
        self.assertEqual(res["categories"], ["auth_token", "url_cred"])
        self.assertFalse(tok in res["text"])
        self.assertFalse("SuperSecret99" in res["text"])

    def test_redact_env(self) -> None:
        """Scrub secret env vars and CLI flags while keeping $VAR refs."""
        cmd = (
            "OPENAI_API_KEY='secret123' DB_PASSWORD=$LIVE_PASS "
            "psql --password=TopSecret42 && curl -u bob:Pass77 https://x.test"
        )
        res = node.SecretScrubber.redact(cmd)
        self.assertEqual(res["redacted_count"], 3)
        self.assertTrue("OPENAI_API_KEY='[REDACTED:env_secret]'" in res["text"])
        self.assertTrue("DB_PASSWORD=$LIVE_PASS" in res["text"])
        self.assertTrue("--password=[REDACTED:cli_secret]" in res["text"])
        self.assertTrue("-u bob:[REDACTED:cli_secret]" in res["text"])

    def test_redactText(self) -> None:
        """Ensure redactText is idempotent across repeated passes."""
        raw = "AWS_SECRET_ACCESS_KEY=xyz987654321 aws s3 ls"
        once = node.SecretScrubber.redactText(raw)
        twice = node.SecretScrubber.redact(once)
        self.assertEqual(twice["text"], once)
        self.assertEqual(twice["redacted_count"], 0)

    def test_hasSecrets(self) -> None:
        """Distinguish benign commands from secret-bearing strings."""
        self.assertFalse(node.SecretScrubber.hasSecrets("python3 app.py"))
        self.assertTrue(
            node.SecretScrubber.hasSecrets("export MY_TOKEN=abcd1234efgh")
        )

    def test_normalizeExe(self) -> None:
        """Normalize full paths, app bundles, login shells, and fallbacks."""
        norm = node.SecretScrubber.normalizeExe
        self.assertEqual(
            norm("/Applications/Emacs.app/Contents/MacOS/Emacs"), "Emacs"
        )
        self.assertEqual(norm("-zsh"), "zsh")
        self.assertEqual(norm("", "/usr/bin/python3 -m http.server"), "python3")
        self.assertEqual(norm(""), "unknown")

    def test_scrubCmdline(self) -> None:
        """Normalize exe, scrub secrets, and cap cmdline length."""
        out = node.SecretScrubber.scrubCmdline(
            "/usr/bin/curl --token=mysecrettok123 https://example.com",
            exe="/usr/bin/curl",
            max_chars=48,
        )
        self.assertEqual(out["exe"], "curl")
        self.assertEqual(out["redacted_count"], 1)
        self.assertFalse("mysecrettok123" in out["cmdline"])
        self.assertLessEqual(len(out["cmdline"]), 48)

    def test_redactEnvMap(self) -> None:
        """Redact sensitive env map keys while preserving benign values."""
        cleaned = node.SecretScrubber.redactEnvMap(
            {
                "PATH": "/usr/bin:/bin",
                "GITHUB_TOKEN": "ghp_" + ("a1b2c3d4e5" * 3),
                "REF_TOKEN": "$EXISTING",
            }
        )
        self.assertEqual(cleaned["PATH"], "/usr/bin:/bin")
        self.assertEqual(cleaned["GITHUB_TOKEN"], "[REDACTED:env_secret]")
        self.assertEqual(cleaned["REF_TOKEN"], "$EXISTING")

    def test_flow_export(self) -> None:
        """Verify PEP 549 package export unwraps SecretScrubber cleanly."""
        importlib.import_module("mxy.node.SecretScrubber")
        self.assertTrue(isinstance(node.SecretScrubber, type))


if __name__ == "__main__":
    unittest.main()
