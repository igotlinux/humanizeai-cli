"""End-to-end unit tests for the humanizeai CLI."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest import mock

from humanizeai_cli import __version__
from humanizeai_cli.cli import build_parser, default_output_path, main
from humanizeai_cli.session import Session
from tests.helpers import CURL_BASH, StubServer


class CliTests(unittest.TestCase):
    def _write_session(self, tmp: str, cookie: str = "c=1") -> str:
        path = os.path.join(tmp, "session.json")
        Session(cookie=cookie, session_id="abc123").save(path)
        return path

    def test_wait_token_default_timeout_is_120s(self) -> None:
        args = build_parser().parse_args(["--wait-token", "--text", "hi"])
        self.assertEqual(args.wait_token, 120.0)

    def test_version_flag_prints_version(self) -> None:
        out = StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(__version__, out.getvalue())

    def test_dry_run_prints_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = StringIO()
            with redirect_stdout(out), redirect_stderr(StringIO()):
                code = main(
                    [
                        "--text",
                        "Hello there.",
                        "--dry-run",
                        "--cookie",
                        "c=1",
                        "--session-file",
                        os.path.join(tmp, "ha-dry.json"),
                    ]
                )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["text"], "Hello there.")

    def test_no_cookie_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            err = StringIO()
            with (
                mock.patch.object(sys.stdin, "isatty", return_value=False),
                redirect_stderr(err),
                redirect_stdout(StringIO()),
            ):
                code = main(
                    [
                        "--text",
                        "hi",
                        "--no-browser-cookies",
                        "--session-file",
                        os.path.join(tmp, "none.json"),
                    ]
                )
        self.assertEqual(code, 2)
        self.assertIn("no cookie", err.getvalue())

    def test_empty_input_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_session(tmp)
            err = StringIO()
            with redirect_stderr(err), redirect_stdout(StringIO()):
                code = main(["--text", "   ", "--session-file", path])
        self.assertEqual(code, 1)
        self.assertIn("empty", err.getvalue())

    def test_from_curl_runs_end_to_end_and_stores_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, StubServer() as server:
            server.httpd.responses = [
                (200, {"result": [{"text": "Humanized!"}], "request_ref": "r1"})
            ]
            curl_path = os.path.join(tmp, "req.txt")
            with open(curl_path, "w", encoding="utf-8") as fh:
                fh.write(CURL_BASH)
            session_path = os.path.join(tmp, "session.json")

            out = StringIO()
            with redirect_stdout(out), redirect_stderr(StringIO()):
                code = main(
                    [
                        "--from-curl",
                        curl_path,
                        "--text",
                        "New text",
                        "--api-url",
                        server.url,
                        "--session-file",
                        session_path,
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(out.getvalue().strip(), "Humanized!")

            sent = server.httpd.requests[0]
            body = json.loads(sent["body"])
            self.assertEqual(body["text"], "New text")
            self.assertEqual(body["turnstileToken"], "1.abc.def")
            self.assertEqual(body["style"], "formal")  # inherited from the cURL
            self.assertEqual(body["mode"], "bypass")
            self.assertIn("cf_clearance", sent["headers"]["Cookie"])

            saved = Session.load(session_path)
            self.assertIn("cf_clearance", saved.cookie)
            self.assertEqual(saved.token, "1.abc.def")

    def test_token_is_reused_on_the_next_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, StubServer() as server:
            server.httpd.responses = [
                (200, {"result": [{"text": "one"}]}),
                (200, {"result": [{"text": "two"}]}),
            ]
            curl_path = os.path.join(tmp, "req.txt")
            with open(curl_path, "w", encoding="utf-8") as fh:
                fh.write(CURL_BASH)
            session_path = os.path.join(tmp, "session.json")

            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                main(
                    [
                        "--from-curl",
                        curl_path,
                        "--text",
                        "a",
                        "--api-url",
                        server.url,
                        "--session-file",
                        session_path,
                    ]
                )
            out = StringIO()
            with redirect_stdout(out), redirect_stderr(StringIO()):
                code = main(
                    ["--text", "b", "--api-url", server.url, "--session-file", session_path]
                )

            self.assertEqual(code, 0)
            self.assertEqual(out.getvalue().strip(), "two")
            self.assertEqual(len(server.httpd.requests), 2)
            self.assertEqual(
                json.loads(server.httpd.requests[1]["body"])["turnstileToken"],
                "1.abc.def",
            )

    def test_batch_mode_writes_each_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, StubServer() as server:
            server.httpd.responses = [
                (200, {"result": [{"text": "H1"}]}),
                (200, {"result": [{"text": "H2"}]}),
            ]
            for name, body in (("a.txt", "first file"), ("b.txt", "second file")):
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as fh:
                    fh.write(body)
            outdir = os.path.join(tmp, "out")
            curl_path = os.path.join(tmp, "req.txt")
            with open(curl_path, "w", encoding="utf-8") as fh:
                fh.write(CURL_BASH)

            with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                code = main(
                    [
                        "--from-curl",
                        curl_path,
                        "-i",
                        os.path.join(tmp, "a.txt"),
                        "-i",
                        os.path.join(tmp, "b.txt"),
                        "--outdir",
                        outdir,
                        "--api-url",
                        server.url,
                        "--session-file",
                        os.path.join(tmp, "s.json"),
                    ]
                )

            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(os.path.join(outdir, "a.human.txt")))
            self.assertTrue(os.path.exists(os.path.join(outdir, "b.human.txt")))
            with open(os.path.join(outdir, "b.human.txt"), encoding="utf-8") as fh:
                self.assertEqual(fh.read().strip(), "H2")

    def test_bad_curl_falls_back_to_cached_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            session_path = os.path.join(tmp, "s.json")
            session = Session(cookie="c=1", token="1." + "z" * 250)
            session.token_saved_at = time.time()
            session.save(session_path)

            bad = os.path.join(tmp, "bad.txt")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write(
                    CURL_BASH.replace(
                        '"turnstileToken":"1.abc.def"', '"turnstileFailure":"timeout"'
                    )
                )

            err = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(err):
                code = main(
                    [
                        "--from-curl",
                        bad,
                        "--text",
                        "hi",
                        "--dry-run",
                        "--session-file",
                        session_path,
                        "--no-browser-cookies",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertIn("Falling back", err.getvalue())

    def test_output_path_naming(self) -> None:
        self.assertEqual(default_output_path("/x/draft.txt", None, ".human"), "/x/draft.human.txt")
        self.assertEqual(
            default_output_path("/x/draft.md", "/out", ".human"), "/out/draft.human.md"
        )
        self.assertEqual(default_output_path("/x/notes", None, ".human"), "/x/notes.human.txt")


if __name__ == "__main__":
    unittest.main()
