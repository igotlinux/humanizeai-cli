"""Local browser cookie discovery and decryption (no network, no evasion)."""

from __future__ import annotations

import glob
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Callable

DEFAULT_COOKIE_HOST = "humanizeai.pro"

_CHROMIUM_BROWSERS: dict[str, tuple[str, str]] = {
    "Chrome": ("Google/Chrome", "Chrome Safe Storage"),
    "Chromium": ("Chromium", "Chromium Safe Storage"),
    "Brave": ("BraveSoftware/Brave-Browser", "Brave Safe Storage"),
    "Edge": ("Microsoft Edge", "Microsoft Edge Safe Storage"),
    "Arc": ("Arc/User Data", "Arc Safe Storage"),
    "Vivaldi": ("Vivaldi", "Vivaldi Safe Storage"),
}


def _app_support_dir() -> str:
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support")
    if os.name == "nt":
        return os.environ.get("LOCALAPPDATA", "")
    return os.path.expanduser("~/.config")


def _chromium_cookie_dbs(rel_base: str) -> list[str]:
    """Return cookie databases for every profile of one Chromium browser, newest first."""
    base = os.path.join(_app_support_dir(), rel_base)
    if not os.path.isdir(base):
        return []
    found: list[str] = []
    for entry in sorted(os.listdir(base)):
        profile = os.path.join(base, entry)
        if not os.path.isdir(profile):
            continue
        for relative in ("Network/Cookies", "Cookies"):
            path = os.path.join(profile, relative)
            if os.path.exists(path):
                found.append(path)
    found.sort(key=os.path.getmtime, reverse=True)
    return found


def _firefox_cookie_dbs() -> list[str]:
    base = os.path.join(_app_support_dir(), "Firefox", "Profiles")
    if not os.path.isdir(base):
        return []
    found = [p for p in glob.glob(os.path.join(base, "*", "cookies.sqlite")) if os.path.exists(p)]
    found.sort(key=os.path.getmtime, reverse=True)
    return found


def _keychain_password(service: str) -> bytes:
    """Read the browser's cookie-encryption password (macOS Keychain / Linux default)."""
    if sys.platform == "darwin":
        try:
            out = subprocess.run(
                ["security", "find-generic-password", "-w", "-s", service],
                capture_output=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return b""
        return out.stdout.strip() if out.returncode == 0 else b""
    # Chromium on Linux falls back to this when no keyring is available.
    return b"peanuts"


def _derive_key(password: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1003, 16)


def _decrypt_chromium(blob: bytes, key: bytes, host_key: str = "") -> str:
    """Decrypt a Chromium cookie value.

    Layout: ``b"v10"`` + AES-128-CBC(key, iv=16 spaces) over ``(sha256(host_key) + value)``.
    Recent Chrome binds each cookie to its domain by prefixing that 32-byte hash.
    """
    if not blob:
        return ""
    if blob[:3] not in (b"v10", b"v11"):
        # v20 is Windows app-bound encryption; older builds stored plaintext.
        return "" if blob[:3] == b"v20" else blob.decode("utf-8", "ignore")
    if not key:
        return ""
    try:
        proc = subprocess.run(
            [
                "openssl",
                "enc",
                "-d",
                "-aes-128-cbc",
                "-K",
                key.hex(),
                "-iv",
                (b" " * 16).hex(),
                "-nopad",
            ],
            input=blob[3:],
            capture_output=True,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    plain = proc.stdout
    if plain and 1 <= plain[-1] <= 16:  # strip PKCS#7 padding
        plain = plain[: -plain[-1]]
    if host_key:
        digest = hashlib.sha256(host_key.encode("utf-8")).digest()
        if plain.startswith(digest):
            plain = plain[len(digest) :]
    return plain.decode("utf-8", "ignore")


def _chrome_time_to_unix(value: int) -> float:
    """Convert Chromium's microseconds since 1601-01-01 into Unix time (0 = session cookie)."""
    if not value:
        return 0.0
    return (value / 1_000_000.0) - 11644473600.0


def _read_cookie_rows(
    db_path: str, kind: str, host: str = DEFAULT_COOKIE_HOST
) -> list[tuple[str, str, str, bytes, float]]:
    """Copy a browser DB aside (avoiding locks) and read raw matching cookie rows."""
    tmpdir = tempfile.mkdtemp(prefix="ha-cookies-")
    local = os.path.join(tmpdir, "cookies.sqlite")
    try:
        shutil.copy2(db_path, local)
        for suffix in ("-wal", "-shm"):
            if os.path.exists(db_path + suffix):
                shutil.copy2(db_path + suffix, local + suffix)
        con = sqlite3.connect(local)
        try:
            pattern = f"%{host}%"
            if kind == "firefox":
                cur = con.execute(
                    "SELECT host, name, value, expiry FROM moz_cookies WHERE host LIKE ?",
                    (pattern,),
                )
                return [(h or "", n, v or "", b"", float(e or 0)) for h, n, v, e in cur.fetchall()]
            cur = con.execute(
                "SELECT host_key, name, value, encrypted_value, expires_utc "
                "FROM cookies WHERE host_key LIKE ?",
                (pattern,),
            )
            return [
                (h or "", n, v or "", bytes(e or b""), _chrome_time_to_unix(int(x or 0)))
                for h, n, v, e, x in cur.fetchall()
            ]
        finally:
            con.close()
    except (OSError, sqlite3.Error):
        return []
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _format_cookie_header(rows: list[tuple[str, str]]) -> str:
    seen: dict[str, str] = {}
    for name, value in rows:
        # A correctly decrypted value is printable ASCII; anything else is garbage.
        if value and all(32 <= ord(ch) < 127 for ch in value):
            seen[name] = value
    return "; ".join(f"{name}={value}" for name, value in seen.items())


def import_browser_cookies(
    host: str = DEFAULT_COOKIE_HOST,
    log: Callable[[str], None] = lambda _m: None,
) -> tuple[str, str]:
    """Return ``(cookie_header, browser_name)`` from the first profile with matching cookies."""
    now = time.time()

    for name, (rel_base, service) in _CHROMIUM_BROWSERS.items():
        for db_path in _chromium_cookie_dbs(rel_base):
            raw = _read_cookie_rows(db_path, "chromium", host=host)
            if not raw:
                continue

            # Only touch the Keychain when this profile actually has encrypted values.
            key = b""
            if any(not plain and encrypted for _h, _n, plain, encrypted, _e in raw):
                password = _keychain_password(service)
                key = _derive_key(password) if password else b""

            pairs: list[tuple[str, str]] = []
            for host_key, cookie_name, plain, encrypted, expires in raw:
                if expires and expires < now:
                    continue
                value = plain or _decrypt_chromium(encrypted, key, host_key)
                pairs.append((cookie_name, value))

            header = _format_cookie_header(pairs)
            if header:
                profile = os.path.basename(os.path.dirname(db_path))
                log(f"Found {host} cookies in {name} ({profile} profile).")
                return header, name

    for db_path in _firefox_cookie_dbs():
        raw = _read_cookie_rows(db_path, "firefox", host=host)
        pairs = [
            (cookie_name, plain)
            for _host, cookie_name, plain, _enc, expires in raw
            if plain and (not expires or expires > now)
        ]
        header = _format_cookie_header(pairs)
        if header:
            log(f"Found {host} cookies in Firefox.")
            return header, "Firefox"

    return "", ""
