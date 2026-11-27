"""Command-line interface for humanizeai-cli."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Callable, Optional

from ._version import __version__
from .chunking import chunk_text
from .client import API_URL, DEFAULT_TIMEOUT, MODES, STYLES, HumanizeResult, WebHumanizer
from .cookies import import_browser_cookies
from .curl import parse_curl
from .errors import HumanizeError
from .session import DEFAULT_SESSION_FILE, DEFAULT_TOKEN_TTL, Session
from .tokens import looks_like_token, prompt_for_token, resolve_token


def humanize_document(
    client: WebHumanizer,
    session: Session,
    token: str,
    text: str,
    *,
    max_words: int,
    style: str,
    mode: str,
    ultra: bool,
    keywords: list[str],
    visible_words: int,
    log: Callable[[str], None],
    on_expired: Optional[Callable[[], str]] = None,
) -> tuple[str, str, list[dict]]:
    """Humanize a whole document chunk by chunk; returns ``(text, token, raw_responses)``."""
    del session  # kept in signature for caller symmetry / future session hooks
    chunks = chunk_text(text, max_words)
    if not chunks:
        return "", token, []

    parts: list[str] = []
    raws: list[dict] = []
    for index, chunk in enumerate(chunks, start=1):
        if len(chunks) > 1:
            log(f"  chunk {index}/{len(chunks)} ({len(chunk.text.split())} words)")

        def send() -> HumanizeResult:
            return client.humanize(
                chunk.text,
                token,
                style=style,
                mode=mode,
                ultra=ultra,
                keywords=keywords,
                visible_words=visible_words,
            )

        try:
            result = send()
        except HumanizeError as exc:
            if exc.is_turnstile_problem and on_expired is not None:
                fresh = on_expired()
                if not fresh:
                    raise
                token = fresh
                result = send()
            else:
                raise

        parts.append(result.text)
        parts.append(chunk.separator)
        if result.raw:
            raws.append(result.raw)

        ratio = len(result.text.split()) / max(1, len(chunk.text.split()))
        if ratio < 0.55:
            log(
                f"  warning: chunk {index} came back {ratio:.0%} of its input length "
                "-- try --max-words 120"
            )

    return "".join(parts).strip(), token, raws


def read_input_text(args: argparse.Namespace) -> str:
    """Read inline, flagged, piped, or interactive stdin text."""
    if args.text_flag is not None:
        return args.text_flag
    if args.text is not None:
        return args.text
    if not sys.stdin.isatty():
        return sys.stdin.read()

    print(
        "Paste the text to humanize, then press Ctrl-D (macOS/Linux) or Ctrl-Z then Enter:",
        file=sys.stderr,
    )
    return sys.stdin.read()


def default_output_path(path: str, outdir: Optional[str], suffix: str) -> str:
    """Derive a non-destructive output path for batch mode."""
    root, ext = os.path.splitext(os.path.basename(path))
    name = f"{root}{suffix}{ext or '.txt'}"
    return os.path.join(outdir, name) if outdir else os.path.join(os.path.dirname(path), name)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="humanizeai",
        description="Humanize text through the humanizeai.pro web endpoint (POST /api/process).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  %(prog)s --wait-token -i examples/sample.txt -o sample.human.txt\n"
            "  pbpaste | %(prog)s --from-curl - --text 'Paste your AI text here'\n"
            "  %(prog)s -i draft.txt -o draft.human.txt\n"
            "  %(prog)s -i abstract.txt -i intro.txt --outdir humanized/\n"
            "  cat draft.txt | %(prog)s\n"
            "  %(prog)s --save-cookie 'ha_aid=...; cf_clearance=...'\n"
        ),
    )
    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("text", nargs="?", default=None, help="Text to humanize (inline).")
    parser.add_argument("--text", dest="text_flag", default=None, help="Text to humanize (flag form).")
    parser.add_argument("-i", "--input", action="append", help="Input UTF-8 file (repeatable).")
    parser.add_argument("-o", "--output", help="Output file (single input only; default: stdout).")
    parser.add_argument("--outdir", help="Directory for generated outputs in batch mode.")
    parser.add_argument("--suffix", default=".human", help="Suffix for batch outputs (default: .human).")

    creds = parser.add_argument_group("credentials")
    creds.add_argument(
        "--from-curl",
        metavar="CURL",
        help="Path to a 'Copy as cURL' dump, or '-' for stdin. Extracts cookie + token.",
    )
    creds.add_argument("--cookie", help="Full Cookie header value (overrides the saved session).")
    creds.add_argument(
        "--save-cookie",
        metavar="COOKIE",
        help="Store this cookie in the session file and exit.",
    )
    creds.add_argument("--token", help="Cloudflare turnstile token for this request.")
    creds.add_argument("--token-command", help="Shell command that prints a fresh turnstile token.")
    creds.add_argument(
        "--token-ttl",
        type=float,
        default=DEFAULT_TOKEN_TTL,
        help=f"Seconds a cached token stays usable (default {int(DEFAULT_TOKEN_TTL)}; 0 disables).",
    )
    creds.add_argument("--no-cache", action="store_true", help="Ignore any cached token.")
    creds.add_argument(
        "--no-browser-cookies",
        action="store_true",
        help="Do not read humanizeai.pro cookies from installed browsers.",
    )
    creds.add_argument(
        "--wait-token",
        nargs="?",
        const=120.0,
        default=0.0,
        type=float,
        metavar="SECONDS",
        help="Poll the clipboard for a token/cURL instead of prompting (default 120s).",
    )
    creds.add_argument(
        "--session-file",
        default=DEFAULT_SESSION_FILE,
        help="Where the session is stored.",
    )
    creds.add_argument(
        "--show-session",
        action="store_true",
        help="Print the stored session (masked) and exit.",
    )

    style = parser.add_argument_group("style")
    style.add_argument(
        "--style",
        choices=STYLES,
        default=None,
        help="Default: standard (or the cURL's value).",
    )
    style.add_argument(
        "--mode",
        choices=MODES,
        default=None,
        help="Default: balanced (or the cURL's value).",
    )
    style.add_argument("--ultra", action="store_true", help="Use the Ultra model (paid accounts).")
    style.add_argument(
        "--keyword",
        action="append",
        dest="keywords",
        help="Keyword to preserve (repeatable).",
    )
    style.add_argument(
        "--visible-words",
        type=int,
        default=200,
        help="Editor visibleWords value (default 200).",
    )

    misc = parser.add_argument_group("misc")
    misc.add_argument(
        "--max-words",
        type=int,
        default=180,
        help=(
            "Split long input into chunks of at most N words (0 = a single request). "
            "The free endpoint returns only ~200 words per response."
        ),
    )
    misc.add_argument("--json", action="store_true", help="Print the full JSON response.")
    misc.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the request payload without sending it.",
    )
    misc.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="Request timeout in seconds.",
    )
    misc.add_argument("--api-url", default=API_URL, help="Endpoint override (default: the live one).")
    misc.add_argument("-q", "--quiet", action="store_true", help="Suppress progress messages.")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """Run the CLI and return an exit status (0 ok, 1 error, 2 missing credentials)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    log: Callable[[str], None] = (
        (lambda _msg: None) if args.quiet else (lambda msg: print(msg, file=sys.stderr))
    )

    try:
        session = Session.load(args.session_file)
    except HumanizeError as exc:
        print(f"Error: {exc.pretty()}", file=sys.stderr)
        return 2

    if args.save_cookie:
        session.cookie = args.save_cookie.strip()
        session.save(args.session_file)
        print(f"Saved cookie to {args.session_file} (mode 600).", file=sys.stderr)
        return 0

    # ---- credentials ----------------------------------------------------- #
    curl_payload: dict = {}
    curl_token = ""
    if args.from_curl:
        try:
            if args.from_curl == "-":
                raw = sys.stdin.read()
            else:
                with open(args.from_curl, "r", encoding="utf-8") as fh:
                    raw = fh.read()
            headers, curl_token, curl_payload = parse_curl(raw)
        except (OSError, HumanizeError) as exc:
            message = (
                exc.pretty()
                if isinstance(exc, HumanizeError)
                else f"Could not read {args.from_curl}: {exc}"
            )
            # A stale/failed cURL is not fatal if a good token is already cached.
            if not session.cached_token(args.token_ttl):
                print(f"Error: {message}", file=sys.stderr)
                return 1
            log(f"Warning: {message}")
            log("Falling back to the cached turnstile token.")
        else:
            session.cookie = headers.get("cookie") or session.cookie
            session.user_agent = headers.get("user-agent") or session.user_agent
            session.accept_language = headers.get("accept-language") or session.accept_language
            session.session_id = str(curl_payload.get("sessionId") or session.session_id)
            if curl_token:
                session.remember_token(curl_token)
                log("Read cookie + turnstile token from the cURL request.")

    if args.cookie:
        session.cookie = args.cookie.strip()

    if args.show_session:
        print(json.dumps(session.describe(), indent=2))
        return 0

    # ---- cookie discovery ------------------------------------------------ #
    if not session.cookie and not args.no_browser_cookies:
        try:
            imported, source = import_browser_cookies(log=log)
        except Exception:  # a locked or unreadable profile must never crash the CLI
            imported, source = "", ""
        if imported:
            session.cookie = imported
            log(f"Imported the humanizeai.pro cookie from {source}.")

    if not session.cookie:
        # Nothing found: walk the user through one paste instead of erroring out.
        if sys.stdin.isatty() and not args.quiet:
            log("No stored session yet, and no browser cookies were readable.")
            token_from_clip = prompt_for_token(session, log)
            if token_from_clip:
                session.remember_token(token_from_clip)
            if session.cookie:
                log("Got the cookie from that request.")
        if not session.cookie:
            print(
                "Error: no cookie available.\n"
                "  Tried:  ~/.humanizeai/session.json and your installed browsers\n"
                "  Fix:    humanizeai --from-curl '<paste Copy as cURL>' --text '...'\n"
                "  Or:     humanizeai --save-cookie '<cookie header>'\n"
                "  Or:     export HUMANIZEAI_COOKIE='...'",
                file=sys.stderr,
            )
            return 2

    # ---- style defaults from the captured request ------------------------ #
    style = args.style or str(curl_payload.get("style") or "standard")
    mode = args.mode or str(curl_payload.get("mode") or "balanced")
    ultra = args.ultra or bool(curl_payload.get("ultra"))
    keywords = (
        args.keywords if args.keywords is not None else list(curl_payload.get("keywords") or [])
    )
    visible_words = args.visible_words
    if args.visible_words == 200 and curl_payload.get("visibleWords"):
        visible_words = int(curl_payload["visibleWords"])

    client = WebHumanizer(session, api_url=args.api_url, timeout=args.timeout)

    # ---- inputs ---------------------------------------------------------- #
    inputs = list(args.input or [])
    if inputs and (args.text is not None or args.text_flag is not None):
        print("Error: use either --text or -i, not both.", file=sys.stderr)
        return 1
    if len(inputs) > 1 and args.output:
        print("Error: -o works with a single -i; use --outdir for batches.", file=sys.stderr)
        return 1

    jobs: list[tuple[Optional[str], str]] = []
    if inputs:
        for path in inputs:
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    jobs.append((path, fh.read()))
            except OSError as exc:
                print(f"Error reading {path}: {exc}", file=sys.stderr)
                return 1
    else:
        try:
            jobs.append((None, read_input_text(args)))
        except OSError as exc:
            print(f"Error reading input: {exc}", file=sys.stderr)
            return 1

    for path, text in jobs:
        if not text.strip():
            print(f"Error: input text is empty{f' ({path})' if path else ''}.", file=sys.stderr)
            return 1

    if args.dry_run:
        _path, text = jobs[0]
        print(
            json.dumps(
                client.build_payload(
                    text,
                    token="<turnstile-token>",
                    style=style,
                    mode=mode,
                    ultra=ultra,
                    keywords=keywords,
                    visible_words=visible_words,
                ),
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    # ---- token ----------------------------------------------------------- #
    cached = "" if args.no_cache else session.cached_token(args.token_ttl)
    try:
        token = resolve_token(
            args.token or (curl_token or None),
            args.token_command,
            cached,
            allow_prompt=True,
            log=log,
            session=session,
            wait_seconds=args.wait_token,
        )
    except HumanizeError as exc:
        print(f"Error: {exc.pretty()}", file=sys.stderr)
        return 2

    if not looks_like_token(token):
        log(
            "Warning: that does not look like a turnstile token; "
            "the request will probably be rejected."
        )

    # Persist what we have: the cookie for next time, the token for the next few minutes.
    session.remember_token(token)
    try:
        session.save(args.session_file)
    except OSError:
        pass  # a read-only home directory should not break a working run

    # ---- run ------------------------------------------------------------- #
    if args.outdir:
        os.makedirs(args.outdir, exist_ok=True)

    failures = 0

    def refresh_token() -> str:
        """Ask for a fresh token when the cached one expires mid-document."""
        if not (sys.stdin.isatty() and not args.quiet):
            return ""
        log("Token rejected or expired.")
        session.forget_token()
        try:
            session.save(args.session_file)
        except OSError:
            pass
        fresh = prompt_for_token(session, log)
        if fresh:
            session.remember_token(fresh)
            try:
                session.save(args.session_file)
            except OSError:
                pass
        return fresh

    for index, (path, text) in enumerate(jobs, start=1):
        label = os.path.basename(path) if path else "stdin"
        words_in = len(text.split())
        chunks = chunk_text(text, args.max_words)

        if len(jobs) > 1:
            log(f"[{index}/{len(jobs)}] {label} ({words_in} words, {len(chunks)} chunk(s))")
        elif len(chunks) > 1:
            log(f"{words_in} words -> {len(chunks)} chunks of <= {args.max_words} words")

        started = time.time()
        try:
            output, token, raws = humanize_document(
                client,
                session,
                token,
                text,
                max_words=args.max_words,
                style=style,
                mode=mode,
                ultra=ultra,
                keywords=keywords,
                visible_words=visible_words,
                log=log,
                on_expired=refresh_token,
            )
        except HumanizeError as exc:
            print(f"Error: {exc.pretty()}", file=sys.stderr)
            failures += 1
            if len(jobs) > 1:
                log("Stopping the batch; the remaining files were not processed.")
                break
            continue

        log(f"Humanized {label} in {time.time() - started:.1f}s ({len(output.split())} words).")

        if args.json:
            payload = raws[0] if len(raws) == 1 else {"chunks": raws}
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            continue

        if args.output:
            target = args.output
        elif len(jobs) > 1 or args.outdir:
            target = default_output_path(path or "stdin.txt", args.outdir, args.suffix)
        else:
            target = None

        if target:
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(output)
                if not output.endswith("\n"):
                    fh.write("\n")
            log(f"Wrote {target}")
        else:
            sys.stdout.write(output)
            if not output.endswith("\n"):
                sys.stdout.write("\n")

    return 1 if failures else 0


def run() -> None:
    """Console script entry point."""
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        raise SystemExit(130)
