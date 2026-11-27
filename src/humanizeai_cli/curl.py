"""Parser for browser DevTools 'Copy as cURL' requests."""

from __future__ import annotations

import json
import re
import shlex
from typing import Optional

from .errors import HumanizeError
from .session import Session

_CURL_HEADER_FLAGS = {"-H", "--header"}
_CURL_COOKIE_FLAGS = {"-b", "--cookie"}
_CURL_DATA_FLAGS = {"-d", "--data", "--data-raw", "--data-binary"}
_CURL_UA_FLAGS = {"-A", "--user-agent"}
_CURL_VALUELESS = {
    "--compressed",
    "-s",
    "--silent",
    "-k",
    "--insecure",
    "-L",
    "--location",
    "--http2",
    "--http1.1",
    "-g",
    "--globoff",
    "-i",
    "--include",
    "-v",
    "--verbose",
}


def parse_curl(text: str) -> tuple[dict[str, str], str, dict]:
    """Extract ``(headers, turnstile_token, payload)`` from a browser 'Copy as cURL'.

    Accepts both bash and cmd flavours as long as headers are passed with ``-H``
    and the JSON body with ``-d`` / ``--data-raw``.
    """
    raw = (text or "").strip()
    if not raw:
        raise HumanizeError("Empty cURL input.")
    if "curl" not in raw.lower():
        raise HumanizeError(
            "That does not look like a cURL command.",
            hint=(
                "In Chrome DevTools > Network > right-click the /api/process request "
                "> Copy > Copy as cURL."
            ),
        )

    cleaned = re.sub(r"\\\r?\n", " ", raw)  # join bash line continuations
    cleaned = cleaned.replace("$'", "'")  # Chrome sometimes uses $'...' quoting
    try:
        parts = shlex.split(cleaned)
    except ValueError as exc:
        raise HumanizeError(f"Could not parse the cURL command: {exc}") from exc

    headers: dict[str, str] = {}
    body: Optional[str] = None
    url: Optional[str] = None
    i = 0
    while i < len(parts):
        part = parts[i]
        nxt = parts[i + 1] if i + 1 < len(parts) else None
        if part in _CURL_HEADER_FLAGS and nxt is not None:
            name, _, value = nxt.partition(":")
            headers[name.strip().lower()] = value.strip()
            i += 2
            continue
        if part in _CURL_COOKIE_FLAGS and nxt is not None:
            headers["cookie"] = nxt.strip()
            i += 2
            continue
        if part in _CURL_UA_FLAGS and nxt is not None:
            headers["user-agent"] = nxt.strip()
            i += 2
            continue
        if part in _CURL_DATA_FLAGS and nxt is not None:
            body = nxt
            i += 2
            continue
        if part in ("-X", "--request", "--url") and nxt is not None:
            if part == "--url":
                url = nxt
            i += 2
            continue
        if part.startswith("http"):
            url = part
        i += 1

    if body is None:
        raise HumanizeError(
            "No request body found in the cURL command.",
            hint="Copy the POST to /api/process (it carries the JSON body with turnstileToken).",
        )
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise HumanizeError(f"The cURL body is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise HumanizeError("The cURL body is not a JSON object.")

    token = str(payload.get("turnstileToken") or "").strip()
    if not token:
        failure = payload.get("turnstileFailure") or payload.get("turnstile_failure")
        if failure:
            raise HumanizeError(
                f"That request carries no token: Cloudflare reported turnstileFailure={failure!r}.",
                hint=(
                    "The browser could not solve Turnstile. Reload humanizeai.pro, wait for the "
                    "widget, then click 'Humanize AI' again (an ad blocker can also cause this)."
                ),
            )
        raise HumanizeError(
            "That request has an empty turnstileToken.",
            hint="Use a request that actually succeeded (HTTP 200) -- a failed one carries no token.",
        )
    if url and "/api/process" not in url:
        raise HumanizeError(f"That cURL targets {url}, not /api/process.")

    return headers, token, payload


def absorb_curl(text: str, session: Session) -> str:
    """Parse a pasted cURL command, update ``session`` in place, and return its token."""
    headers, token, payload = parse_curl(text)
    session.cookie = headers.get("cookie") or session.cookie
    session.user_agent = headers.get("user-agent") or session.user_agent
    session.accept_language = headers.get("accept-language") or session.accept_language
    session.session_id = str(payload.get("sessionId") or session.session_id)
    return token
