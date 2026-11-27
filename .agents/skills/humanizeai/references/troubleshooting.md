# Troubleshooting & Runtime Reference

## Speed, Length & Chunking

- **Speed:** roughly 2.5 seconds per 180 words (500 words ≈ 8s; 2,000 words ≈ 35s).
- **Output length:** usually 5–15% longer than the input.
- **Automatic chunking:** text over `--max-words` (default `180`) is split on
  paragraph boundaries, then sentence boundaries, then hard word boundaries
  for unpunctuated 300+ word sentences.
- **Chunk seams:** chunks are processed independently. For smoother transitions,
  humanize one section at a time or split at headings.
- **Truncation warning:** if `stderr` warns that a chunk returned `< 55%` of its
  input length, retry with `--max-words 120`.

## Failure Playbook

| `stderr` message | Cause | Fix |
| --- | --- | --- |
| `no cookie available` | Browser never visited `humanizeai.pro`, or profile DB unreadable | Have the user visit `humanizeai.pro` once, or pass a copied `POST /api/process` cURL via `--from-curl` / `--wait-token` |
| `No turnstile token available` | Token expired (> 30 min) or not cached | Rerun with `--wait-token` and ask the user to copy a fresh `POST /api/process` cURL |
| `turnstileFailure='timeout'` | Cloudflare widget timed out (stale tab or ad blocker) | Have the user reload `humanizeai.pro`, pause ad blockers, wait a few seconds, enter sample text, and click **Humanize AI** again |
| `That request has an empty turnstileToken` | User copied a failed (non-200) request or `OPTIONS` preflight | Have the user copy the **POST** `/api/process` row that returned HTTP **200** |
| `HTTP 403` | Token rejected or expired mid-run | Ask the user for a fresh cURL/token |
| `HTTP 429` | Upstream rate limit hit | Wait a few minutes before continuing |
| `HTTP 500` / `502` / `503` / `504` | Upstream outage (automatically retried twice) | Retry later |

## Environment Variables

Optional overrides for `~/.humanizeai/session.json`:

- `HUMANIZEAI_COOKIE`
- `HUMANIZEAI_TURNSTILE_TOKEN`
- `HUMANIZEAI_SESSION_ID`
- `HUMANIZEAI_USER_AGENT`
