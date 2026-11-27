"""Unit tests for document chunking and multi-chunk orchestration."""

from __future__ import annotations

import unittest

from humanizeai_cli.chunking import chunk_text
from humanizeai_cli.cli import humanize_document
from humanizeai_cli.errors import HumanizeError
from humanizeai_cli.session import Session
from tests.helpers import FakeClient


class ChunkingTests(unittest.TestCase):
    def test_short_text_is_one_chunk(self) -> None:
        self.assertEqual(len(chunk_text("Just a few words here.", 180)), 1)

    def test_chunks_respect_limit_and_reassemble(self) -> None:
        text = " ".join(f"Sentence number {i} is here." for i in range(60))
        chunks = chunk_text(text, 20)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c.text.split()) <= 20 for c in chunks))
        rebuilt = "".join(c.text + c.separator for c in chunks)
        self.assertEqual(rebuilt, text)

    def test_paragraph_boundaries_are_preferred(self) -> None:
        doc = "a a a.\n\nb b b.\n\nc c c."
        chunks = chunk_text(doc, 4)
        self.assertEqual([c.text for c in chunks], ["a a a.", "b b b.", "c c c."])
        self.assertEqual("".join(c.text + c.separator for c in chunks), doc)

    def test_overlong_sentence_is_hard_split(self) -> None:
        doc = " ".join(f"w{i}" for i in range(50)) + "."
        chunks = chunk_text(doc, 10)
        self.assertTrue(all(len(c.text.split()) <= 10 for c in chunks))
        self.assertEqual(" ".join(c.text for c in chunks), doc)

    def test_zero_disables_chunking(self) -> None:
        doc = "x " * 500
        self.assertEqual(len(chunk_text(doc, 0)), 1)

    def test_document_sends_one_request_per_chunk(self) -> None:
        text = " ".join(f"word{i}." for i in range(90))
        client = FakeClient()
        out, _token, raws = humanize_document(
            client,  # type: ignore[arg-type]
            Session(),
            "1.tok",
            text,
            max_words=30,
            style="standard",
            mode="balanced",
            ultra=False,
            keywords=[],
            visible_words=200,
            log=lambda _m: None,
        )
        self.assertGreater(len(client.calls), 1)
        self.assertTrue(all(len(c.split()) <= 30 for c in client.calls))
        self.assertEqual(out, text)
        self.assertEqual(len(raws), len(client.calls))

    def test_truncated_chunk_is_flagged(self) -> None:
        logs: list[str] = []
        text = " ".join(f"word{i}." for i in range(40))
        client = FakeClient(lambda _t: "too short")
        humanize_document(
            client,  # type: ignore[arg-type]
            Session(),
            "1.tok",
            text,
            max_words=40,
            style="standard",
            mode="balanced",
            ultra=False,
            keywords=[],
            visible_words=200,
            log=logs.append,
        )
        self.assertTrue(any("warning" in line for line in logs))

    def test_expired_token_is_refreshed_once(self) -> None:
        calls = {"n": 0}

        class _ExpiringClient(FakeClient):
            def humanize(self, text, token, **_kw):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise HumanizeError("bad token", status=403, hint="turnstile")
                return super().humanize(text, token)

        text = " ".join(f"word{i}." for i in range(40))
        out, token, _raws = humanize_document(
            _ExpiringClient(),  # type: ignore[arg-type]
            Session(),
            "1.old",
            text,
            max_words=20,
            style="standard",
            mode="balanced",
            ultra=False,
            keywords=[],
            visible_words=200,
            log=lambda _m: None,
            on_expired=lambda: "1.new",
        )
        self.assertEqual(token, "1.new")
        self.assertEqual(out, text)


if __name__ == "__main__":
    unittest.main()
