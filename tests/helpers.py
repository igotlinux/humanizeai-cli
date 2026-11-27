"""Shared test fixtures, HTTP stub server, and helpers."""

from __future__ import annotations

import http.server
import json
import threading

from humanizeai_cli.client import HumanizeResult
from humanizeai_cli.session import Session

CURL_BASH = """curl 'https://www.humanizeai.pro/api/process' \\
  -H 'accept: */*' \\
  -H 'content-type: application/json' \\
  -H 'cookie: ha_aid=abc; cf_clearance=xyz' \\
  -H 'user-agent: Mozilla/5.0 Test' \\
  --data-raw '{"test_allultra":null,"text":"old text","trialNumber":0,"alg":0,"sessionId":"abc123","keywords":["keepme"],"style":"formal","isLogged":false,"ultra":false,"mode":"bypass","isSample":false,"turnstileToken":"1.abc.def","turnstileWaitMs":0,"visibleWords":200}' \\
  --compressed"""


class _StubHandler(http.server.BaseHTTPRequestHandler):
    """Records each request and replays a scripted sequence of responses."""

    protocol_version = "HTTP/1.1"

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        server = self.server  # type: ignore[assignment]
        server.requests.append({"path": self.path, "headers": dict(self.headers), "body": raw})
        status, payload = (
            server.responses.pop(0) if len(server.responses) > 1 else server.responses[0]
        )
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        pass


class StubServer:
    """Context-managed local HTTP server for testing ``WebHumanizer`` and the CLI."""

    def __init__(self) -> None:
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
        self.httpd.requests = []  # type: ignore[attr-defined]
        self.httpd.responses = []  # type: ignore[attr-defined]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/api/process"

    def __enter__(self) -> StubServer:
        self.thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class FakeClient:
    """Stands in for ``WebHumanizer``; records each chunk it is asked to humanize."""

    def __init__(self, transform=None) -> None:
        self.calls: list[str] = []
        self.transform = transform or (lambda text: text)

    def humanize(self, text: str, token: str, **_kwargs) -> HumanizeResult:
        del token
        self.calls.append(text)
        return HumanizeResult(text=self.transform(text), raw={"ok": True})


def sample_session() -> Session:
    """Return a deterministic ``Session`` for unit tests."""
    return Session(cookie="ha_aid=abc; cf_clearance=xyz", session_id="srr3z8cdqwmwywry1m")
