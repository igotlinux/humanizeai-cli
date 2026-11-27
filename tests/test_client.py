"""Unit tests for request payloads, headers, retries, and HTTP error handling."""

from __future__ import annotations

import json
import unittest

from humanizeai_cli.client import WebHumanizer
from humanizeai_cli.errors import HumanizeError, MissingCredentials
from humanizeai_cli.session import Session
from tests.helpers import StubServer, sample_session


class PayloadTests(unittest.TestCase):
    def test_payload_matches_web_app_shape(self) -> None:
        client = WebHumanizer(sample_session())
        payload = client.build_payload(
            "Hello world.", "1.token", style="formal", mode="bypass", ultra=True
        )

        self.assertEqual(
            set(payload),
            {
                "test_allultra",
                "text",
                "trialNumber",
                "alg",
                "sessionId",
                "keywords",
                "style",
                "isLogged",
                "ultra",
                "mode",
                "isSample",
                "turnstileToken",
                "turnstileWaitMs",
                "visibleWords",
            },
        )
        self.assertEqual(payload["text"], "Hello world.")
        self.assertEqual(payload["sessionId"], "srr3z8cdqwmwywry1m")
        self.assertEqual(payload["style"], "formal")
        self.assertEqual(payload["mode"], "bypass")
        self.assertTrue(payload["ultra"])
        self.assertIsNone(payload["test_allultra"])

    def test_headers_carry_cookie_and_origin(self) -> None:
        headers = WebHumanizer(sample_session())._headers()
        self.assertEqual(headers["Cookie"], "ha_aid=abc; cf_clearance=xyz")
        self.assertEqual(headers["Origin"], "https://www.humanizeai.pro")


class ClientTests(unittest.TestCase):
    def test_success_returns_text_and_ref(self) -> None:
        with StubServer() as server:
            server.httpd.responses = [
                (200, {"result": [{"text": "Human words."}], "request_ref": "ref-1"})
            ]
            result = WebHumanizer(
                sample_session(), api_url=server.url, sleep_fn=lambda _s: None
            ).humanize("AI words.", "1.token")
            self.assertEqual(result.text, "Human words.")
            self.assertEqual(result.request_ref, "ref-1")
            sent = server.httpd.requests[0]
            self.assertEqual(json.loads(sent["body"])["text"], "AI words.")
            self.assertIn("cf_clearance", sent["headers"]["Cookie"])

    def test_turnstile_403_is_flagged(self) -> None:
        with StubServer() as server:
            server.httpd.responses = [
                (403, {"error": "turnstile_failed", "message": "Turnstile verification failed"})
            ]
            with self.assertRaises(HumanizeError) as ctx:
                WebHumanizer(
                    sample_session(), api_url=server.url, sleep_fn=lambda _s: None
                ).humanize("x", "1.bad")
            self.assertTrue(ctx.exception.is_turnstile_problem)
            self.assertIn("cURL", ctx.exception.hint or "")

    def test_500_is_retried_then_succeeds(self) -> None:
        with StubServer() as server:
            server.httpd.responses = [(500, {"error": "boom"}), (200, {"result": [{"text": "ok"}]})]
            delays: list[float] = []
            result = WebHumanizer(
                sample_session(), api_url=server.url, max_retries=2, sleep_fn=delays.append
            ).humanize("x", "1.token")
            self.assertEqual(result.text, "ok")
            self.assertEqual(len(server.httpd.requests), 2)
            self.assertEqual(len(delays), 1)

    def test_html_challenge_page_is_reported(self) -> None:
        with StubServer() as server:
            server.httpd.responses = [(200, b"<html>Just a moment...</html>")]
            with self.assertRaises(HumanizeError) as ctx:
                WebHumanizer(
                    sample_session(), api_url=server.url, sleep_fn=lambda _s: None
                ).humanize("x", "1.token")
            self.assertIn("non-JSON", str(ctx.exception))

    def test_empty_text_rejected(self) -> None:
        with self.assertRaises(HumanizeError):
            WebHumanizer(sample_session()).humanize("   ", "1.token")

    def test_missing_cookie_rejected(self) -> None:
        with self.assertRaises(MissingCredentials):
            WebHumanizer(Session(cookie="")).humanize("hi", "1.token")


if __name__ == "__main__":
    unittest.main()
