---
name: humanizeai
description: >-
  Rewrite AI-sounding prose into more natural text using the humanizeai-cli
  command-line tool (humanizeai.pro web endpoint). Use this skill whenever the
  user asks to humanize, rewrite, or make prose, essays, papers, drafts, or
  documentation sound more natural using humanizeai / humanizeai-cli.
---

# Humanize Prose with `humanizeai-cli`

Use `humanizeai` to rewrite plain prose into natural-sounding text. The tool
reads your local browser's `humanizeai.pro` cookies automatically and caches a
human-supplied Cloudflare Turnstile token for ~30 minutes (`~/.humanizeai/session.json`).

> **Never** attempt to solve or bypass Cloudflare Turnstile with a headless
> browser, scraper, console hook, or CAPTCHA service. Always ask the user for a
> fresh token when none is cached.

## 1. Check CLI & Session Availability

Run a single check before invoking the tool:

```bash
if command -v humanizeai >/dev/null 2>&1; then
  CLI="humanizeai"
elif [ -d src/humanizeai_cli ]; then
  CLI="PYTHONPATH=src python3 -m humanizeai_cli"
else
  echo "MISSING_CLI"
fi
```

- If `MISSING_CLI`, instruct the user to install it:
  ```bash
  pipx install git+https://github.com/igotlinux/humanizeai-cli.git
  # or: pip install git+https://github.com/igotlinux/humanizeai-cli.git
  ```
- Inspect the cached session without spending a request:
  ```bash
  $CLI --show-session
  ```
  If `token` is non-empty and `token_age` is under `1800s`, you can run directly.
  Otherwise, follow Step 2.

## 2. Obtain a Turnstile Token from the Human (when expired or missing)

A cached token stays valid for ~30 minutes. When missing or expired (or if a
command exits with code `2`), start the command with `--wait-token` (or ask the
user to run it interactively) and give them these exact steps:

1. Open [`https://www.humanizeai.pro`](https://www.humanizeai.pro) in Chrome,
   Brave, Edge, Arc, Vivaldi, or Firefox.
2. Open DevTools (`Cmd+Opt+I` on macOS, `Ctrl+Shift+I` on Windows/Linux) and
   switch to the **Network** tab **before** submitting. Filter by `process` (or
   **Fetch/XHR**).
3. Type or paste any short dummy sentence into the website's text box (for
   example: `This is a short sample sentence to trigger the request.`) — the
   site will **not** send `/api/process` if the input box is empty.
4. Click **Humanize AI** once and wait for the `POST /api/process` row to finish
   with status **200**.
5. Right-click that `process` row → **Copy** → **Copy as cURL** (choose **Copy
   as cURL (bash)** on Windows).

`--wait-token` picks the cURL dump up from the clipboard automatically, stores
both the cookie and the token in `~/.humanizeai/session.json` (`0600`), and
continues. Every subsequent run reuses the cached token until it expires.

> **Why not a browser Console JS snippet?** Cloudflare marks `cf_clearance` as
> `HttpOnly`, so JavaScript in DevTools Console (`document.cookie`) cannot read
> it. **Copy as cURL** is the browser-native step that captures both the
> `HttpOnly` cookie and the JSON `turnstileToken` together.

## 3. Run the Rewriter Safely

```bash
# Single prose file -> new output file (standard case)
$CLI -i draft.txt -o draft.human.txt

# With style / mode options
$CLI --style academic --mode balanced -i section.txt -o section.human.txt

# Inline paragraph -> stdout
$CLI --text "Paste a plain prose paragraph here."

# Batch mode -> outputs written to a directory
$CLI -i abstract.txt -i intro.txt --outdir humanized/
```

Useful flags:
- `--style`: `standard`, `academic`, `formal`, `simple`, `flowing`, `informal`, `expand`, `shorten`
- `--mode`: `quality`, `balanced`, `bypass`
- `--max-words N`: chunk size (default `180`; endpoint caps responses at ~200 words)
- `--keyword WORD`: repeatable term to preserve verbatim
- `--dry-run`: preview payload without sending a request
- `-q`: quiet (suppress progress on `stderr`)

### Handling Markdown, LaTeX, or Mixed Files

**Never run `humanizeai` directly on source code or files containing fenced
code blocks, Markdown tables, JSON, or LaTeX commands** — non-prose syntax gets
rewritten and corrupted.

When asked to humanize prose inside a Markdown or mixed document (such as a
`README.md`):

1. Extract **only** the plain-prose paragraphs into a temporary `.txt` file.
2. Run `$CLI -i /tmp/prose.txt -o /tmp/prose.human.txt`.
3. Verify exit code `0` and inspect the rewritten prose.
4. Fold the rewritten prose back into the original document while keeping all
   fenced code blocks, CLI flags, inline code spans, tables, and URLs intact.

## 4. Validate Output & Report Back

- **`stdout`** carries only humanized text (empty when `-o` is used).
- **`stderr`** carries progress and warnings — never treat it as document text.
- Always check the exit code before reading output:
  - `0` — success
  - `1` — invalid input, API rejection, or network error
  - `2` — missing cookie or token (ask the user for a fresh token; never retry in a loop)
- Never overwrite the source file directly with `-o`; always write to a new file.
- Never run multiple concurrent `humanizeai` processes sharing the same session file.
- Report back to the user: **input word count**, **output word count**, **exit code**, and **output path**.

For error messages, rate limits, and chunking details, see
[references/troubleshooting.md](./references/troubleshooting.md).
