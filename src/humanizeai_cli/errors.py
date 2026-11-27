"""Custom exception hierarchy for humanizeai-cli."""

from __future__ import annotations

from typing import Optional


class HumanizeError(Exception):
    """An error returned by (or while talking to) the humanizeai.pro endpoint."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        hint: Optional[str] = None,
        raw: Optional[dict] = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.hint = hint
        self.raw = raw or {}

    def pretty(self) -> str:
        """Format the error with HTTP status and actionable hint when present."""
        out = str(self)
        if self.status is not None:
            out = f"HTTP {self.status}: {out}"
        if self.hint:
            out += f"\n  hint: {self.hint}"
        return out

    @property
    def is_turnstile_problem(self) -> bool:
        """Return True when the error looks like a rejected or expired Turnstile token."""
        text = f"{self} {self.code or ''} {self.hint or ''}".lower()
        return self.status == 403 or "turnstile" in text or "challenge" in text


class MissingCredentials(HumanizeError):
    """Raised when the browser cookie or the Turnstile token is absent."""
