# Contributing to humanizeai-cli

Contributions are welcome! Please keep the project focused, well-tested, and free of third-party runtime dependencies.

## Development Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Running Tests

All tests use Python's standard library `unittest` and run completely offline:

```bash
python3 -m unittest -v
```

If you have `pytest` installed, `pytest` works out of the box too.

## Guidelines

1. **Zero runtime dependencies** — keep `src/humanizeai_cli/` strictly Python 3.9+ standard library only.
2. **No CAPTCHA / anti-bot bypasses** — pull requests that attempt to defeat Cloudflare Turnstile or automate browser challenges will not be accepted.
3. **Add unit tests** for every bug fix or feature under `tests/`.
4. **Keep `stdout` clean** — human-facing progress and diagnostics belong on `stderr`; `stdout` is reserved for rewritten text or `--json` / `--dry-run` output.
5. **Format and lint** (optional, if installed):
   ```bash
   ruff check src tests
   ```
