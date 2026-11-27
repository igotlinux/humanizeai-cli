"""Unit tests for local browser cookie discovery and decryption."""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest import mock

from humanizeai_cli import cookies


def _encrypt_v10(plaintext: bytes, key: bytes) -> bytes:
    """Mimic Chrome: v10 + AES-128-CBC(16-space IV) over PKCS#7-padded plaintext."""
    pad = 16 - (len(plaintext) % 16)
    padded = plaintext + bytes([pad]) * pad
    out = subprocess.run(
        ["openssl", "enc", "-aes-128-cbc", "-K", key.hex(), "-iv", (b" " * 16).hex(), "-nopad"],
        input=padded,
        capture_output=True,
        check=True,
    ).stdout
    return b"v10" + out


@unittest.skipUnless(shutil.which("openssl"), "openssl not available")
class BrowserCookieTests(unittest.TestCase):
    def test_decrypt_strips_domain_binding_prefix(self) -> None:
        key = cookies._derive_key(b"test-password")
        host = ".humanizeai.pro"
        value = "c6b98434-a3c0-4e72-9288-90cf4c9178e0"
        blob = _encrypt_v10(hashlib.sha256(host.encode()).digest() + value.encode(), key)

        self.assertEqual(cookies._decrypt_chromium(blob, key, host), value)
        # Without the host the 32-byte hash would leak into the value.
        self.assertNotEqual(cookies._decrypt_chromium(blob, key), value)

    def test_decrypt_returns_empty_without_key(self) -> None:
        self.assertEqual(cookies._decrypt_chromium(b"v10abc", b""), "")

    def test_plaintext_values_pass_through(self) -> None:
        self.assertEqual(cookies._decrypt_chromium(b"plain-value", b"key"), "plain-value")

    def test_header_skips_non_ascii_garbage(self) -> None:
        header = cookies._format_cookie_header(
            [("good", "value"), ("bad", "g\u01b8arbage"), ("empty", "")]
        )
        self.assertEqual(header, "good=value")

    def test_reads_firefox_rows_for_custom_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cookies.sqlite")
            con = sqlite3.connect(path)
            con.execute("CREATE TABLE moz_cookies (host TEXT, name TEXT, value TEXT, expiry INTEGER)")
            con.execute("INSERT INTO moz_cookies VALUES ('.humanizeai.pro','ha_aid','abc',0)")
            con.execute("INSERT INTO moz_cookies VALUES ('.example.com','other','nope',0)")
            con.commit()
            con.close()

            rows = cookies._read_cookie_rows(path, "firefox")
            self.assertEqual(
                [(h, n, v) for h, n, v, _e, _x in rows],
                [(".humanizeai.pro", "ha_aid", "abc")],
            )

            other_rows = cookies._read_cookie_rows(path, "firefox", host="example.com")
            self.assertEqual(
                [(h, n, v) for h, n, v, _e, _x in other_rows],
                [(".example.com", "other", "nope")],
            )

    def test_import_returns_empty_when_no_browser_has_cookies(self) -> None:
        with (
            mock.patch.object(cookies, "_chromium_cookie_dbs", return_value=[]),
            mock.patch.object(cookies, "_firefox_cookie_dbs", return_value=[]),
        ):
            self.assertEqual(cookies.import_browser_cookies(), ("", ""))


if __name__ == "__main__":
    unittest.main()
