"""HTTP client for POST https://www.humanizeai.pro/api/process."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional

from .errors import HumanizeError, MissingCredentials
from .session import Session

API_URL = "https://www.humanizeai.pro/api/process"
ORIGIN = "https://www.humanizeai.pro"
DEFAULT_TIMEOUT = 180.0

STYLES = (
    "standard",
    "academic",
    "simple",
    "flowing",
    "informal",
    "formal",
    "expand",
    "shorten",
)
MODES = ("quality", "balanced", "bypass")


@dataclass
class HumanizeResult:
    """Parsed response returned by the humanizeai.pro endpoint."""

    text: str
    request_ref: Optional[str] = None
    raw: Optional[dict] = None


def _retry_after(headers, data: dict) -> Optional[float]:
    if headers is not None:
        value = headers.get("Retry-After")
        if value:
            try:
                return max(0.0, float(value))
            except ValueError:
                pass
    estimate = data.get("estimatedMinutes") if isinstance(data, dict) else None
    if isinstance(estimate, (int, float)) and estimate > 0:
        return float(estimate) * 60.0
    return None


class WebHumanizer:
    """Thin zero-dependency client for ``POST https://www.humanizeai.pro/api/process``."""

    def __init__(
        self,
        session: Session,
        *,
        api_url: str = API_URL,
        timeout: float = DEFAULT_TIMEOUT,
        max_retries: int = 2,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.session = session.normalized()
        self.api_url = api_url
        self.timeout = timeout
        self.max_retries = max_retries
        self._sleep = sleep_fn

    def build_payload(
        self,
        text: str,
        token: str,
        *,
        style: str = "standard",
        mode: str = "balanced",
        ultra: bool = False,
        keywords: Optional[list[str]] = None,
        trial_number: int = 0,
        alg: int = 0,
        is_logged: bool = False,
        is_sample: bool = False,
        visible_words: int = 200,
        turnstile_wait_ms: int = 0,
    ) -> dict:
        """Build the JSON request body expected by the web endpoint."""
        return {
            "test_allultra": None,
            "text": text,
            "trialNumber": trial_number,
            "alg": alg,
            "sessionId": self.session.session_id,
            "keywords": keywords or [],
            "style": style,
            "isLogged": is_logged,
            "ultra": ultra,
            "mode": mode,
            "isSample": is_sample,
            "turnstileToken": token,
            "turnstileWaitMs": turnstile_wait_ms,
            "visibleWords": visible_words,
        }

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Accept-Language": self.session.accept_language,
            "Cache-Control": "max-age=0",
            "Content-Type": "application/json",
            "Origin": ORIGIN,
            "Referer": f"{ORIGIN}/",
            "User-Agent": self.session.user_agent,
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
            "Cookie": self.session.cookie,
        }

    def humanize(
        self,
        text: str,
        token: str,
        *,
        style: str = "standard",
        mode: str = "balanced",
        ultra: bool = False,
        keywords: Optional[list[str]] = None,
        trial_number: int = 0,
        alg: int = 0,
        is_logged: bool = False,
        is_sample: bool = False,
        visible_words: int = 200,
        turnstile_wait_ms: int = 0,
    ) -> HumanizeResult:
        """Send a single text chunk to the endpoint with exponential backoff on 5xx/network errors."""
        if not text or not text.strip():
            raise HumanizeError("Input text is empty.")
        if not self.session.cookie:
            raise MissingCredentials(
                "No cookie configured.",
                hint="Run once with --from-curl (it stores the cookie) or --save-cookie '<cookie>'.",
            )

        payload = self.build_payload(
            text,
            token,
            style=style,
            mode=mode,
            ultra=ultra,
            keywords=keywords,
            trial_number=trial_number,
            alg=alg,
            is_logged=is_logged,
            is_sample=is_sample,
            visible_words=visible_words,
            turnstile_wait_ms=turnstile_wait_ms,
        )
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = self._headers()

        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            request = urllib.request.Request(
                self.api_url, data=body, headers=headers, method="POST"
            )
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    raw = response.read().decode("utf-8", errors="replace")
                return self._parse_success(raw)

            except urllib.error.HTTPError as exc:
                status = exc.code
                try:
                    error_body = exc.read().decode("utf-8", errors="replace")
                finally:
                    exc.close()
                error = self._http_error(status, error_body, exc.headers)
                # 5xx is worth retrying; 4xx is not.
                if status in (500, 502, 503, 504) and attempt < self.max_retries:
                    last_error = error
                    retry_after = _retry_after(exc.headers, error.raw)
                    self._sleep(
                        retry_after if retry_after is not None else 2.0 * (2**attempt)
                    )
                    continue
                raise error from exc

            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_error = exc
                if attempt < self.max_retries:
                    self._sleep(2.0 * (2**attempt))
                    continue
                raise HumanizeError(
                    f"Network error contacting {self.api_url}: {exc}",
                    hint="Check your connection, VPN, or whether humanizeai.pro is reachable.",
                ) from exc

        raise HumanizeError(f"Request failed after retries: {last_error}")

    @staticmethod
    def _parse_success(raw: str) -> HumanizeResult:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise HumanizeError(
                f"Endpoint returned non-JSON (probably a Cloudflare challenge page): {raw[:200]!r}",
                hint="Your cf_clearance cookie has expired. Copy a fresh request as cURL and rerun.",
            )

        result = data.get("result") if isinstance(data, dict) else None
        if isinstance(result, list) and result and isinstance(result[0], dict):
            text = result[0].get("text")
            if isinstance(text, str):
                return HumanizeResult(text=text, request_ref=data.get("request_ref"), raw=data)

        message = ""
        if isinstance(data, dict):
            message = str(data.get("error") or data.get("message") or "")[:300]
        raise HumanizeError(
            f"Unexpected response shape{': ' + message if message else ''}",
            raw=data if isinstance(data, dict) else {},
        )

    @staticmethod
    def _http_error(status: int, body: str, headers) -> HumanizeError:
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            data = {}
        if not isinstance(data, dict):
            data = {}

        code = str(data.get("error") or data.get("code") or "") or None
        message = str(data.get("message") or data.get("error") or "").strip()
        lowered = (message + " " + body[:500]).lower()

        hint: Optional[str] = None
        if status == 403 or "turnstile" in lowered or "challenge" in lowered:
            hint = (
                "The token was rejected or already used. Copy a fresh request as cURL "
                "(or a fresh turnstileToken) and rerun."
            )
        elif status == 429:
            hint = "Rate limited. Wait a little, or use the paid API (api.humanizeai.pro) instead."
        elif status == 401:
            hint = "Session cookie rejected. Copy a fresh request as cURL."
        elif status >= 500:
            hint = "Server-side failure on humanizeai.pro; retry later."

        if not message:
            message = body.strip()[:300] or "request failed"
        return HumanizeError(message, status=status, code=code, hint=hint, raw=data)
