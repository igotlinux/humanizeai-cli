"""CLI client and Python library for the humanizeai.pro web endpoint."""

from __future__ import annotations

from ._version import __version__
from .chunking import TextChunk, chunk_text
from .cli import build_parser, default_output_path, humanize_document, main, run
from .client import API_URL, DEFAULT_TIMEOUT, MODES, ORIGIN, STYLES, HumanizeResult, WebHumanizer
from .cookies import import_browser_cookies
from .curl import absorb_curl, parse_curl
from .errors import HumanizeError, MissingCredentials
from .session import DEFAULT_SESSION_FILE, DEFAULT_TOKEN_TTL, Session
from .tokens import clean_token, extract_token_from_text, looks_like_token, resolve_token

__all__ = [
    "__version__",
    "API_URL",
    "DEFAULT_SESSION_FILE",
    "DEFAULT_TIMEOUT",
    "DEFAULT_TOKEN_TTL",
    "MODES",
    "ORIGIN",
    "STYLES",
    "HumanizeError",
    "HumanizeResult",
    "MissingCredentials",
    "Session",
    "TextChunk",
    "WebHumanizer",
    "absorb_curl",
    "build_parser",
    "chunk_text",
    "clean_token",
    "default_output_path",
    "extract_token_from_text",
    "humanize_document",
    "import_browser_cookies",
    "looks_like_token",
    "main",
    "parse_curl",
    "resolve_token",
    "run",
]
