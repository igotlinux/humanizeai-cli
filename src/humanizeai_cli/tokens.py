"""Turnstile token parsing, clipboard polling, prompting, and resolution."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from typing import Callable, Optional

from .curl import absorb_curl
from .errors import HumanizeError, MissingCredentials
from .session import Session

_TOKEN_PATTERN = re.compile(r"1\.[A-Za-z0-9_\-.]{200,}")


def _read_clipboard() -> str:
    """Best-effort clipboard read on macOS, Windows, and Linux. Returns ``""`` if unavailable."""
    commands = [
        ["pbpaste"],
        ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
        ["wl-paste", "-n"],
        ["xclip", "-selection", "clipboard", "-o"],
        ["xsel", "--clipboard", "--output"],
    ]
    for cmd in commands:
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    return ""


def clean_token(value: str) -> str:
    """Strip surrounding quotes and optional ``turnstileToken=`` prefix."""
    token = (value or "").strip().strip("'\"")
    if token.lower().startswith("turnstiletoken="):
        token = token.split("=", 1)[1]
    return token.strip().strip("'\"")


def looks_like_token(token: str) -> bool:
    """Return True if ``token`` matches the shape of a Cloudflare Turnstile token."""
    return token.startswith("1.") and len(token) > 200


def extract_token_from_text(text: str, session: Session) -> str:
    """Extract a token from a cURL dump, JSON payload, log line, or bare token string."""
    blob = (text or "").strip()
    if not blob:
        return ""

    if "curl" in blob.lower():
        try:
            return absorb_curl(blob, session)
        except HumanizeError:
            pass

    if blob.startswith("{"):
        try:
            payload = json.loads(blob)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and payload.get("turnstileToken"):
            token = clean_token(str(payload["turnstileToken"]))
            if token:
                if payload.get("sessionId"):
                    session.session_id = str(payload["sessionId"])
                return token

    match = _TOKEN_PATTERN.search(blob)
    if match:
        return match.group(0)

    cleaned = clean_token(blob)
    return cleaned if looks_like_token(cleaned) else ""


def _live_line(text: str, live: bool) -> None:
    if live:
        sys.stderr.write("\r" + text[:110].ljust(110))
        sys.stderr.flush()


def _clear_line(live: bool) -> None:
    if live:
        sys.stderr.write("\r" + " " * 110 + "\r")
        sys.stderr.flush()


def wait_for_clipboard_token(
    session: Session,
    seconds: float,
    log: Callable[[str], None],
    poll: float = 0.4,
) -> str:
    """Poll the clipboard until a usable Turnstile token appears or ``seconds`` elapse."""
    log(f"Waiting up to {int(seconds)}s for a turnstile token on your clipboard.")
    log("  1. Open https://www.humanizeai.pro and open DevTools (Cmd-Opt-I / Ctrl-Shift-I) -> Network tab")
    log("  2. Filter Network by 'process' (or Fetch/XHR)")
    log("  3. Paste any short test sentence into the site's text box and click 'Humanize AI'")
    log("  4. Right-click the POST /api/process row (status 200) > Copy > Copy as cURL")
    log("I pick it up automatically. Ctrl-C cancels.")

    started = time.time()
    deadline = started + seconds
    live = sys.stderr.isatty()
    previous: Optional[str] = None
    last_tick = 0.0

    while time.time() < deadline:
        clip = _read_clipboard()
        size = len(clip)

        if clip and clip != previous:
            previous = clip
            token = extract_token_from_text(clip, session)
            if token:
                _clear_line(live)
                log(f"Got a token from the clipboard ({size} bytes).")
                return token
            reason = (
                "that cURL has no turnstileToken (a failed request carries none)"
                if "curl" in clip.lower()
                else "no token in it"
            )
            _clear_line(live)
            log(f"Clipboard changed ({size} bytes) but {reason}. Still waiting...")
            last_tick = 0.0

        elapsed = time.time() - started
        if live:
            if time.time() - last_tick >= 0.4:
                _live_line(
                    f"  waiting {elapsed:4.0f}s / {int(seconds)}s  |  clipboard {size:>6} bytes",
                    live,
                )
                last_tick = time.time()
        elif elapsed - last_tick >= 10:
            log(f"  ... still waiting ({elapsed:.0f}s / {int(seconds)}s)")
            if 19 < elapsed < 21:
                log("  hint: DevTools must already be open on Network before you click Humanize.")
            elif 59 < elapsed < 61:
                log("  hint: the cURL must come from a request that returned 200 (it carries the token).")
            last_tick = elapsed

        time.sleep(poll)

    _clear_line(live)
    log(f"No token appeared within {int(seconds)}s.")
    return ""


def prompt_for_token(session: Session, log: Callable[[str], None]) -> str:
    """Interactively prompt the user to paste a cURL command or read the clipboard."""
    log("I need a fresh Cloudflare token.")
    log("  1. Open https://www.humanizeai.pro -> DevTools > Network tab (filter by 'process')")
    log("  2. Paste any short test sentence into the box and click 'Humanize AI'")
    log("  3. Right-click the POST /api/process row (status 200) > Copy > Copy as cURL")
    typed = input("Paste the cURL (or token), or press Enter to read the clipboard: ").strip()
    blob = typed or _read_clipboard()
    if not blob:
        return ""

    token = extract_token_from_text(blob, session)
    if token:
        return token

    lowered = blob.lower()
    if "turnstilefailure" in lowered or "turnstile_failure" in lowered:
        log("That request has no token -- the site reports turnstileFailure='timeout'.")
        log("Cloudflare gave up before minting one. Reload humanizeai.pro, wait a few")
        log("seconds for the widget, then click Humanize AI again.")
    elif "curl" in lowered:
        log("That cURL carries no turnstileToken (it comes from a request that failed).")
    else:
        log("No turnstileToken found in that text.")
    return ""


def resolve_token(
    explicit: Optional[str],
    token_command: Optional[str],
    cached: str,
    *,
    allow_prompt: bool,
    log: Callable[[str], None] = lambda _msg: None,
    session: Optional[Session] = None,
    wait_seconds: float = 0.0,
) -> str:
    """Resolve a Turnstile token in priority order: flag -> cache -> command -> clipboard -> prompt."""
    if explicit:
        return clean_token(explicit)
    if cached:
        log("Reusing the cached turnstile token.")
        return cached

    if token_command:
        out = subprocess.run(token_command, shell=True, capture_output=True, text=True, timeout=60)
        if out.returncode != 0:
            raise HumanizeError(
                f"--token-command failed (exit {out.returncode}): {out.stderr.strip()[:300]}"
            )
        token = clean_token(out.stdout)
        if token:
            return token
        raise HumanizeError("--token-command produced no output.")

    if allow_prompt and session is not None and wait_seconds > 0 and sys.stdin.isatty():
        token = wait_for_clipboard_token(session, wait_seconds, log)
        if token:
            return token

    if allow_prompt and sys.stdin.isatty() and session is not None:
        token = prompt_for_token(session, log)
        if token:
            return token

    raise MissingCredentials(
        "No turnstile token available.",
        hint=(
            "Run with --wait-token or --from-curl '<paste>' to supply one from your browser, "
            "or pass --token '<token>' / set HUMANIZEAI_TURNSTILE_TOKEN."
        ),
    )
