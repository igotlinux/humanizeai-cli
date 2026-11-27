"""Session persistence, environment overrides, and Turnstile token caching."""

from __future__ import annotations

import json
import os
import secrets
import string
import time
from dataclasses import dataclass

from .errors import HumanizeError

DEFAULT_SESSION_FILE = os.path.expanduser("~/.humanizeai/session.json")
DEFAULT_TOKEN_TTL = 1800.0
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)
DEFAULT_ACCEPT_LANGUAGE = "en-GB,en-US;q=0.9,en;q=0.8"

_SESSION_ALPHABET = string.ascii_lowercase + string.digits


@dataclass
class Session:
    """Browser cookie, metadata, and cached Turnstile token for a session."""

    cookie: str = ""
    session_id: str = ""
    user_agent: str = DEFAULT_USER_AGENT
    accept_language: str = DEFAULT_ACCEPT_LANGUAGE
    token: str = ""
    token_saved_at: float = 0.0

    @staticmethod
    def new_session_id() -> str:
        """Generate a 20-character lowercase alphanumeric session ID."""
        return "".join(secrets.choice(_SESSION_ALPHABET) for _ in range(20))

    def normalized(self) -> Session:
        """Return a trimmed copy with defaults populated."""
        return Session(
            cookie=self.cookie.strip(),
            session_id=self.session_id.strip() or self.new_session_id(),
            user_agent=self.user_agent.strip() or DEFAULT_USER_AGENT,
            accept_language=self.accept_language.strip() or DEFAULT_ACCEPT_LANGUAGE,
            token=self.token.strip(),
            token_saved_at=self.token_saved_at,
        )

    def cached_token(self, ttl: float) -> str:
        """Return the cached token if it is still within ``ttl`` seconds."""
        if not self.token or ttl <= 0:
            return ""
        if (time.time() - self.token_saved_at) > ttl:
            return ""
        return self.token

    def remember_token(self, token: str) -> None:
        """Cache ``token`` with the current timestamp."""
        self.token = token.strip()
        self.token_saved_at = time.time()

    def forget_token(self) -> None:
        """Clear any cached Turnstile token."""
        self.token = ""
        self.token_saved_at = 0.0

    def to_dict(self) -> dict:
        """Serialize the session to a JSON-compatible dictionary."""
        return {
            "cookie": self.cookie,
            "session_id": self.session_id,
            "user_agent": self.user_agent,
            "accept_language": self.accept_language,
            "token": self.token,
            "token_saved_at": self.token_saved_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Session:
        """Deserialize a session from a JSON dictionary."""
        if not isinstance(data, dict):
            raise ValueError("session file must contain a JSON object")
        try:
            saved_at = float(data.get("token_saved_at") or 0.0)
        except (TypeError, ValueError):
            saved_at = 0.0
        return cls(
            cookie=str(data.get("cookie") or ""),
            session_id=str(data.get("session_id") or ""),
            user_agent=str(data.get("user_agent") or DEFAULT_USER_AGENT),
            accept_language=str(data.get("accept_language") or DEFAULT_ACCEPT_LANGUAGE),
            token=str(data.get("token") or ""),
            token_saved_at=saved_at,
        )

    @classmethod
    def load(cls, path: str = DEFAULT_SESSION_FILE) -> Session:
        """Load the saved session from disk, letting environment variables override it."""
        session = cls()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    session = cls.from_dict(json.load(fh))
            except (OSError, ValueError) as exc:
                raise HumanizeError(f"Could not read session file {path}: {exc}") from exc

        env_token = os.environ.get("HUMANIZEAI_TURNSTILE_TOKEN")
        if env_token is not None:
            token = env_token
            token_saved_at = time.time() if env_token.strip() else 0.0
        else:
            token = session.token
            token_saved_at = session.token_saved_at

        session = cls(
            cookie=os.environ.get("HUMANIZEAI_COOKIE", session.cookie),
            session_id=os.environ.get("HUMANIZEAI_SESSION_ID", session.session_id),
            user_agent=os.environ.get("HUMANIZEAI_USER_AGENT", session.user_agent),
            accept_language=session.accept_language,
            token=token,
            token_saved_at=token_saved_at,
        )
        return session.normalized()

    def save(self, path: str = DEFAULT_SESSION_FILE) -> None:
        """Persist the session to ``path`` with private ``0600`` permissions."""
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)
            fh.write("\n")

    def describe(self) -> dict[str, str]:
        """Return a safe-to-print representation with secrets masked."""

        def mask(value: str, keep: int = 12) -> str:
            if not value:
                return ""
            return f"{value[:keep]}...({len(value)} chars)"

        age = f"{time.time() - self.token_saved_at:.0f}s" if self.token else ""
        return {
            "cookie": mask(self.cookie),
            "session_id": self.session_id,
            "token": mask(self.token, 8),
            "token_age": age,
            "user_agent": self.user_agent,
        }
