# humanizeai-cli — Operating Guide for AI Agents

A command-line tool that rewrites AI-sounding prose so it reads more naturally.
Give it text or a file; it gives back rewritten text. One file in, one file out.

Everything below is what an agent needs to operate the CLI safely.

---

## 1. Prerequisites before the first run

| Requirement | Who provides it | How often |
| --- | --- | --- |
| Python 3.9+ with `humanizeai` installed (or `PYTHONPATH=src python3 -m humanizeai_cli`) | already in repo / venv | once |
| Chrome (or Brave/Edge/Arc/Vivaldi/Firefox) with `humanizeai.pro` opened at least once | the human | once |
| A Cloudflare Turnstile token | the human, copied from the browser | every ~30 minutes of use |

The browser cookie is read automatically from the local browser profile. The Turnstile
token only exists inside a real browser, so a human must copy it. That is the single
manual step.

---

## 2. The token rule (read before running anything)

A token stays valid for roughly 30 minutes and is cached locally after first use.

1. First run of a session: start the CLI with `--wait-token`.
2. Tell the human: *"Open `humanizeai.pro`, open DevTools > Network (filter by `process`),
   paste any short test sentence into the box, click **Humanize AI**, wait for the
   `POST /api/process` row (status 200), then right-click it and choose **Copy > Copy as cURL**."*
3. The CLI reads both the cookie and token from the clipboard automatically and continues.
4. Every subsequent run reuses the cached token until it expires.

Never attempt to obtain a token programmatically with a headless browser, a scraper,
or a CAPTCHA-solving service. It does not work and is explicitly unsupported.

---

## 3. Commands

If installed via `pip install -e .`, invoke `humanizeai` directly (otherwise substitute
`PYTHONPATH=src python3 -m humanizeai_cli`):

```bash
# A file in, a file out (the standard case)
humanizeai -i draft.txt -o draft.human.txt

# First run of a session: wait for the human to copy the token
humanizeai --wait-token -i draft.txt -o draft.human.txt

# Inline string in, rewritten text on stdout
humanizeai --text "Paste the paragraph here."

# stdin in, stdout out (compose with other tools)
cat draft.txt | humanizeai > draft.human.txt

# Batch mode: outputs land in a directory
humanizeai -i abstract.txt -i intro.txt --outdir humanized/

# Inspect cached session or preview payload without spending a request
humanizeai --show-session
humanizeai -i draft.txt --dry-run
```

Useful options: `--style` (`standard`, `academic`, `formal`, `simple`, `flowing`,
`informal`, `expand`, `shorten`), `--mode` (`quality`, `balanced`, `bypass`),
`--max-words N` (chunk size, default `180`), `-q` (quiet).

---

## 4. Output contract

- **`stdout` carries only the humanized text.** Capture it directly.
- **`stderr` carries progress and warnings.** Never treat it as content.
- With `-o`, output goes to that file and `stdout` remains empty.
- Input files are never modified; a new file is written.
- Batch mode writes one file per input: `name.txt` → `name.human.txt`.
- Output is non-deterministic. Running twice produces different wording; never diff runs.

Exit codes:

| Code | Meaning | Action |
| --- | --- | --- |
| `0` | Success | Read the output |
| `1` | Bad input, API rejection, network failure | Read `stderr`, fix the cause |
| `2` | Missing cookie or token | Rerun with `--wait-token` and ask the human |

---

## 5. What to expect

- **Speed:** roughly 2.5 seconds per 180 words (500 words ≈ 8s, 2,000 words ≈ 35s).
- **Length:** output is typically 5–15% longer than input.
- **Automatic chunking:** inputs over 180 words are split along paragraph/sentence
  boundaries, humanized in pieces, and reassembled automatically.
- **Chunk seams:** each chunk is rewritten independently without seeing adjacent
  chunks, so mid-paragraph splits can read slightly disjointed. Feed one section at a
  time or split at headings for best flow.

---

## 6. Limits and pitfalls

- The endpoint returns at most ~200 words per request (hence chunking).
- Tokens expire. In an interactive run the CLI prompts for a refresh; in a
  non-interactive run the file fails cleanly rather than writing partial output.
- Rate limiting (`HTTP 429`) can happen on long runs. Pause before continuing.
- **Do not run on code.** Markdown fences, source code, JSON, and LaTeX commands are
  treated as prose and will be corrupted.
- Very long single sentences (300+ words without punctuation) are hard-split at word
  boundaries.

---

## 7. Failure playbook

| Message on `stderr` | Cause | Fix |
| --- | --- | --- |
| `no cookie available` | Browser never visited the site, or no supported browser found | Human opens `humanizeai.pro` once |
| `No turnstile token available` | Token expired or never supplied | Rerun with `--wait-token` |
| `turnstileFailure='timeout'` | Browser could not mint a token (stale page or ad blocker) | Human reloads the page, disables blockers, clicks Humanize again |
| `HTTP 403` | Token rejected or already used | Obtain a fresh token |
| `HTTP 429` | Rate limited | Wait a few minutes |
| `HTTP 500/503` | Upstream service outage | Retry later |

---

## 8. Rules for the agent

1. Always write to a new file; never overwrite the source document.
2. Check the exit code before consuming the output.
3. On exit code `2`, ask the human for a fresh token — never retry in a loop.
4. Never run the tool on source code or files containing fenced code blocks.
5. Do not run multiple concurrent instances sharing the same session file.
6. Report back to the human: input word count, output word count, exit code, and output path.
