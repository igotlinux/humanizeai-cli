# humanizeai-cli

A zero-dependency Python CLI and library for text rewriting via the [`humanizeai.pro`](https://www.humanizeai.pro) web endpoint (`POST /api/process`).

> **Note:** This client interacts with the web application's endpoint, not the paid public API (`api.humanizeai.pro/v1`). It does not try to work around or crack Cloudflare Turnstile in any way — instead, it lets you transfer your own browser's session cookie and Turnstile token quickly and repeatedly.

## Features

- **Zero runtime dependencies** — uses the Python 3.9+ standard library only (`urllib`, `sqlite3`, `argparse`, `dataclasses`).
- **Automatic document chunking** — breaks up long texts on paragraph and sentence boundaries (`--max-words 180` by default) to stay within the endpoint's ~200-word per-request limit and stitches them back together.
- **Simple browser handoff** —
  - Reads existing `humanizeai.pro` cookies locally from Chrome, Chromium, Brave, Edge, Arc, Vivaldi, or Firefox without sending them anywhere.
  - Parses Chrome and Firefox DevTools **Copy as cURL** dumps (`--from-curl`).
  - Watches your clipboard (`--wait-token`) and caches valid tokens locally (`~/.humanizeai/session.json`, `0600` permissions) for 30 minutes (`--token-ttl 1800`).
- **Unix-style CLI** — takes inline text, `stdin`, single files (`-i`/`-o`), or batch mode (`-i ... --outdir`), keeping `stdout` clean for rewritten text and logging progress to `stderr`.
- **Agent-ready** — includes operating instructions in [`AGENTS.md`](AGENTS.md) with clear exit codes and a non-destructive output policy.

## Installation

Requires **Python 3.9+**.

```bash
# Clone the repository
git clone https://github.com/igotlinux/humanizeai-cli.git
cd humanizeai-cli

# Install into a virtual environment (recommended)
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Or run directly without installing:

```bash
PYTHONPATH=src python3 -m humanizeai_cli --help
```

## Quick Start

### 1. First run of a session (supply a Turnstile token once)

Go to [`humanizeai.pro`](https://www.humanizeai.pro) once in your browser to make sure cookies exist, then run:

```bash
humanizeai --wait-token -i examples/sample.txt -o sample.human.txt
```

While it waits:
1. Open browser DevTools (`Cmd+Opt+I` / `Ctrl+Shift+I`) on the **Network** tab.
2. Click **Humanize AI** once at `humanizeai.pro`.
3. Right-click the `/api/process` request → **Copy** → **Copy as cURL**.

It automatically picks up the cURL or token from your clipboard, caches it for 30 minutes, and processes your file.

You can also pipe a copied cURL request directly:

```bash
pbpaste | humanizeai --from-curl - -i examples/sample.txt -o sample.human.txt
```

### 2. Subsequent runs (token cached)

```bash
# File in, file out
humanizeai -i examples/sample.txt -o sample.human.txt

# Inline text to stdout
humanizeai --text "Paste a paragraph here to rewrite."

# Pipe from stdin
cat examples/sample.txt | humanizeai > sample.human.txt

# Batch mode (writes abstract.human.txt, intro.human.txt, ...)
humanizeai -i abstract.txt -i intro.txt --outdir humanized/

# Inspect cached session (secrets masked) or preview payload without sending
humanizeai --show-session
humanizeai -i examples/sample.txt --dry-run
```

## CLI Reference

### Input & Output

| Flag | Description |
| --- | --- |
| `text` / `--text TEXT` | Inline text to humanize. |
| `-i, --input PATH` | Input UTF-8 file (repeatable for batch mode). |
| `-o, --output PATH` | Output file path (single input; default is `stdout`). |
| `--outdir DIR` | Output directory for batch mode. |
| `--suffix STR` | Filename suffix for batch outputs (default: `.human`). |

### Credentials & Session

| Flag | Description |
| --- | --- |
| `--wait-token [SECONDS]` | Poll clipboard for a Turnstile token or cURL dump (default: `120` seconds). |
| `--from-curl PATH\|-` | Extract cookie, headers, style defaults, and token from a saved cURL dump or `stdin`. |
| `--cookie VALUE` | Override the HTTP `Cookie` header for this run. |
| `--save-cookie VALUE` | Persist a `Cookie` header to the session file and exit. |
| `--token VALUE` | Supply a Turnstile token directly. |
| `--token-command CMD` | Shell command whose stdout yields a fresh token. |
| `--token-ttl SECONDS` | Cached token lifetime in seconds (default: `1800`; `0` disables caching). |
| `--no-cache` | Ignore any cached token for this run. |
| `--no-browser-cookies` | Skip reading cookies from local browser profiles. |
| `--session-file PATH` | Custom session file path (default: `~/.humanizeai/session.json`). |
| `--show-session` | Print the stored session with secrets masked and exit. |

### Style & Processing

| Flag | Description |
| --- | --- |
| `--style STYLE` | `standard`, `academic`, `simple`, `flowing`, `informal`, `formal`, `expand`, `shorten`. |
| `--mode MODE` | `quality`, `balanced`, `bypass`. |
| `--ultra` | Enable the Ultra model (paid accounts). |
| `--keyword WORD` | Keyword to preserve (repeatable). |
| `--max-words N` | Maximum words per chunk (default: `180`; `0` disables chunking). |
| `--json` | Emit the raw JSON response(s) to `stdout`. |
| `--dry-run` | Print the request payload without sending an HTTP request. |
| `-q, --quiet` | Suppress progress logs on `stderr`. |

### Environment Variables

Session fields can also be overridden via environment variables:

- `HUMANIZEAI_COOKIE`
- `HUMANIZEAI_TURNSTILE_TOKEN`
- `HUMANIZEAI_SESSION_ID`
- `HUMANIZEAI_USER_AGENT`

### Exit Codes

| Code | Meaning |
| --- | --- |
| `0` | Success |
| `1` | Invalid input, network error, or API rejection |
| `2` | Missing browser cookie or Turnstile token |
| `130` | Cancelled via `Ctrl-C` |

## Python API

You can also import and use the client directly from Python:

```python
from humanizeai_cli import Session, WebHumanizer, chunk_text

session = Session.load()
client = WebHumanizer(session)

for chunk in chunk_text("Your long text goes here...", max_words=180):
    result = client.humanize(
        chunk.text,
        token=session.cached_token(ttl=1800),
        style="academic",
        mode="balanced",
    )
    print(result.text, end=chunk.separator)
```

## Project Structure

```text
humanizeai-cli/
├── src/humanizeai_cli/
│   ├── __init__.py      # Public package API
│   ├── __main__.py      # Enables `python -m humanizeai_cli`
│   ├── cli.py           # CLI parser, batch runner, entry point
│   ├── client.py        # HTTP client, retries, error mapping
│   ├── chunking.py      # Paragraph/sentence-aware text splitting
│   ├── cookies.py       # Local Chromium/Firefox cookie import
│   ├── curl.py          # DevTools "Copy as cURL" parser
│   ├── errors.py        # Custom exception hierarchy
│   ├── session.py       # Session file storage & token TTL cache
│   └── tokens.py        # Clipboard polling, extraction & prompts
├── tests/               # Unit tests (stdlib unittest, no network required)
├── examples/            # Sample input text
├── AGENTS.md            # Operating guide for AI agents
├── CONTRIBUTING.md      # Development & PR guidelines
└── pyproject.toml       # Packaging & tool configuration
```

## Running Tests

The test suite uses Python's built-in `unittest` module and a local stub HTTP server, without accessing any network or installing external packages:

```bash
python3 -m unittest -v
```

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `no cookie available` | Browser has never visited the site, or cookie DB is inaccessible | Open `humanizeai.pro` once in your browser, or run with `--from-curl` |
| `No turnstile token available` | Token expired or not yet cached | Rerun with `--wait-token` and copy a `/api/process` cURL |
| `turnstileFailure='timeout'` | Cloudflare widget did not complete in the browser | Reload `humanizeai.pro`, pause ad blockers, wait a few seconds, and retry |
| `HTTP 403` | Token rejected or expired | Copy a fresh `/api/process` cURL |
| `HTTP 429` | Rate limited by upstream service | Wait a few minutes before continuing |

## Disclaimer

This software is not an official client and is not associated with or endorsed by `humanizeai.pro` in any way. Follow the service's terms of use and rate limits. Do not use it to process code, JSON, or LaTeX blocks, since non-prose syntax will be rewritten.

## License

Released under the [MIT License](LICENSE).
