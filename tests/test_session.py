"""Unit tests for session storage, permissions, environment overrides, and TTL."""

from __future__ import annotations

import os
import stat
import tempfile
import time
import unittest
from unittest import mock

from humanizeai_cli.session import Session


class SessionTests(unittest.TestCase):
    def test_save_then_load_roundtrip_with_private_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "session.json")
            Session(cookie="c=1", session_id="abc123").save(path)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            loaded = Session.load(path)
            self.assertEqual(loaded.cookie, "c=1")
            self.assertEqual(loaded.session_id, "abc123")

    def test_env_overrides_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "session.json")
            Session(cookie="from-file", session_id="id1").save(path)
            with mock.patch.dict(os.environ, {"HUMANIZEAI_COOKIE": "from-env"}):
                self.assertEqual(Session.load(path).cookie, "from-env")

    def test_env_token_override_refreshes_timestamp(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "session.json")
            stale = Session(cookie="c=1", token="1.old", token_saved_at=1.0)
            stale.save(path)
            with mock.patch.dict(os.environ, {"HUMANIZEAI_TURNSTILE_TOKEN": "1.fresh"}):
                loaded = Session.load(path)
            self.assertEqual(loaded.cached_token(60), "1.fresh")

    def test_token_cache_respects_ttl(self) -> None:
        session = Session(cookie="c=1")
        session.remember_token("1.token")
        self.assertEqual(session.cached_token(60), "1.token")
        self.assertEqual(session.cached_token(0), "")
        session.token_saved_at = time.time() - 600
        self.assertEqual(session.cached_token(60), "")
        self.assertEqual(session.cached_token(1200), "1.token")

    def test_describe_masks_secrets(self) -> None:
        session = Session(cookie="secret-cookie-value", token="1.secret-token")
        described = session.describe()
        self.assertNotIn("secret-cookie-value", described["cookie"])
        self.assertNotIn("1.secret-token", described["token"])

    def test_generated_session_id_is_20_chars(self) -> None:
        self.assertEqual(len(Session.new_session_id()), 20)


if __name__ == "__main__":
    unittest.main()
