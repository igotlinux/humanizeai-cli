"""Unit tests for Turnstile token extraction, clipboard polling, and resolution."""

from __future__ import annotations

import json
import unittest
from contextlib import redirect_stderr
from io import StringIO
from unittest import mock

from humanizeai_cli import tokens
from humanizeai_cli.errors import MissingCredentials
from humanizeai_cli.session import Session
from tests.helpers import CURL_BASH, sample_session


class TokenExtractionTests(unittest.TestCase):
    def test_token_from_bare_token(self) -> None:
        token = "1." + "a" * 250
        self.assertEqual(tokens.extract_token_from_text(token, sample_session()), token)

    def test_token_from_curl(self) -> None:
        session = Session()
        token = tokens.extract_token_from_text(CURL_BASH, session)
        self.assertEqual(token, "1.abc.def")
        self.assertIn("cf_clearance", session.cookie)

    def test_token_from_unrelated_text(self) -> None:
        self.assertEqual(tokens.extract_token_from_text("hello world", sample_session()), "")

    def test_token_from_json_payload(self) -> None:
        token = "1." + "d" * 250
        blob = json.dumps({"text": "x", "turnstileToken": token, "sessionId": "abc"})
        session = Session()
        self.assertEqual(tokens.extract_token_from_text(blob, session), token)
        self.assertEqual(session.session_id, "abc")

    def test_token_from_noisy_log_line(self) -> None:
        token = "1." + "e" * 250
        self.assertEqual(
            tokens.extract_token_from_text(f'turnstileToken: "{token}",', sample_session()),
            token,
        )

    def test_wait_accepts_content_already_on_clipboard(self) -> None:
        token = "1." + "c" * 250
        with (
            mock.patch.object(tokens, "_read_clipboard", return_value=token),
            redirect_stderr(StringIO()),
        ):
            found = tokens.wait_for_clipboard_token(Session(), 2.0, lambda _m: None, poll=0.01)
        self.assertEqual(found, token)

    def test_wait_times_out_without_token(self) -> None:
        with (
            mock.patch.object(tokens, "_read_clipboard", return_value="just some unrelated text"),
            redirect_stderr(StringIO()),
        ):
            found = tokens.wait_for_clipboard_token(Session(), 0.08, lambda _m: None, poll=0.01)
        self.assertEqual(found, "")

    def test_wait_for_clipboard_token_picks_up_change(self) -> None:
        token = "1." + "b" * 250
        values = ["", "", token]

        def next_clip() -> str:
            return values.pop(0) if values else token

        with (
            mock.patch.object(tokens, "_read_clipboard", side_effect=next_clip),
            redirect_stderr(StringIO()),
        ):
            found = tokens.wait_for_clipboard_token(Session(), 2.0, lambda _m: None, poll=0.01)
        self.assertEqual(found, token)


class PromptTests(unittest.TestCase):
    def test_prompt_explains_turnstile_timeout(self) -> None:
        failed = CURL_BASH.replace(
            '"turnstileToken":"1.abc.def"', '"turnstileFailure":"timeout"'
        )
        logs: list[str] = []
        session = Session()
        with mock.patch("builtins.input", return_value=failed):
            token = tokens.prompt_for_token(session, logs.append)
        self.assertEqual(token, "")
        self.assertTrue(any("turnstileFailure" in line for line in logs))

    def test_prompt_returns_token_from_curl(self) -> None:
        session = Session()
        with mock.patch("builtins.input", return_value=CURL_BASH):
            token = tokens.prompt_for_token(session, lambda _m: None)
        self.assertEqual(token, "1.abc.def")
        self.assertIn("cf_clearance", session.cookie)


class TokenResolutionTests(unittest.TestCase):
    def test_clean_token_strips_quotes_and_prefix(self) -> None:
        self.assertEqual(tokens.clean_token('"1.abc.def"'), "1.abc.def")
        self.assertEqual(tokens.clean_token("turnstileToken=1.abc"), "1.abc")

    def test_cached_token_is_preferred_over_prompt(self) -> None:
        self.assertEqual(
            tokens.resolve_token(None, None, "1.cached", allow_prompt=False),
            "1.cached",
        )

    def test_missing_token_raises_with_hint(self) -> None:
        with self.assertRaises(MissingCredentials) as ctx:
            tokens.resolve_token(None, None, "", allow_prompt=False)
        self.assertIn("--from-curl", ctx.exception.hint or "")


if __name__ == "__main__":
    unittest.main()
