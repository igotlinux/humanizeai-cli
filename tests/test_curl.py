"""Unit tests for browser 'Copy as cURL' parsing."""

from __future__ import annotations

import unittest

from humanizeai_cli.curl import parse_curl
from humanizeai_cli.errors import HumanizeError
from tests.helpers import CURL_BASH


class CurlTests(unittest.TestCase):
    def test_parses_bash_multiline_curl(self) -> None:
        headers, token, payload = parse_curl(CURL_BASH)
        self.assertEqual(token, "1.abc.def")
        self.assertEqual(headers["cookie"], "ha_aid=abc; cf_clearance=xyz")
        self.assertEqual(headers["user-agent"], "Mozilla/5.0 Test")
        self.assertEqual(payload["sessionId"], "abc123")
        self.assertEqual(payload["style"], "formal")
        self.assertEqual(payload["keywords"], ["keepme"])

    def test_rejects_empty_token(self) -> None:
        bad = CURL_BASH.replace('"1.abc.def"', '""')
        with self.assertRaises(HumanizeError) as ctx:
            parse_curl(bad)
        self.assertIn("empty turnstileToken", str(ctx.exception))

    def test_rejects_non_curl_input(self) -> None:
        with self.assertRaises(HumanizeError):
            parse_curl("just some text")

    def test_turnstile_timeout_is_explained(self) -> None:
        failed = CURL_BASH.replace(
            '"turnstileToken":"1.abc.def"',
            '"turnstileFailure":"timeout","turnstileWaitMs":4001',
        )
        with self.assertRaises(HumanizeError) as ctx:
            parse_curl(failed)
        self.assertIn("turnstileFailure", str(ctx.exception))
        self.assertIn("Reload", ctx.exception.hint or "")

    def test_rejects_wrong_endpoint(self) -> None:
        wrong = CURL_BASH.replace("/api/process", "/api/other")
        with self.assertRaises(HumanizeError):
            parse_curl(wrong)


if __name__ == "__main__":
    unittest.main()
