# FIXES — what was wrong in `bot__3.py` and what the rebuild does

## 2026-12-01: database REMOVED (user request)

The Postgres version crashed on Render in a restart loop:
`SSL: CERTIFICATE_VERIFY_FAILED — self-signed certificate in
certificate chain` on every connection to the Supabase pooler
(aws-1-ap-northeast-1). The pooler presents a self-signed chain
that the default TLS context rejects. An SSL-context fix was
written and unit-tested, but the user asked to drop the database
entirely instead — no DATABASE_URL, no SSL trouble, nothing to
configure for storage. So: `database.py` is deleted, `asyncpg`
is gone from `requirements.txt`, `render.yaml` has no database,
and storage is `store.py` (JSON, atomic saves, one lock).
Honest limit: points reset on redeploy (Render gives each deploy
a fresh filesystem); restarts keep the file.

## Critical bugs from the original file (fixed)

1. **Secrets hard-coded in the file** — `BOT_TOKEN`, `CHECKER_AUTH`,
   `CHECKER_API_KEY` were plain text in source. Any GitHub push
   leaks them. → All config is env-only now (`.env`, never committed;
   `.gitignore` blocks it; `bot.py` fails fast with a readable error
   if a secret is missing). Rotate the old checker key — it has been
   shared in files before.
2. **JSON-file "database" with no lock** — global dicts + whole-file
   rewrite on every deduction. Two concurrent handlers could
   interleave and corrupt the file (then `load_json` returns `{}`
   → all points gone). → `store.py`: one `asyncio.Lock` around
   every mutation + atomic write (temp file + `os.replace`); a
   corrupt file is backed up to `data.json.corrupt` and the bot
   starts fresh instead of crashing.
3. **Failed checks still cost points** — points were deducted before
   the check, with no refund on API error/timeout. → Deduct up front,
   then auto-refund every `Check Failed` result. A failed check
   never costs a point.
4. **Status classification was wrong (substring matching)** — the
   Fresh list contained `"ok"`, `"0"`, `"valid"`, `"free"`, `"ready"`:
   `"invalid"` contains `"valid"` → Fresh; `"flood_wait_30"` contains
   `"0"` → Fresh; `"not_ready"` contains `"ready"` → Fresh. A paid
   checker showing wrong Fresh numbers is the worst bug here. →
   `checker.classify()` splits the status into TOKENS first
   (`"invalid"` is one token, never `"valid"`) and anything unknown
   maps to `failed`, never Fresh.
5. **GET request with a JSON body** — `requests.get(url, json=...)`.
   Many servers/proxies drop GET bodies, so checks could silently
   come back empty. → `POST` with retries (3 attempts, backoff).
6. **Settings buttons never answered the callback** — no
   `answer_callback_query`, so the button spinner spun until
   timeout (same class of bug as the main bot's slow Refresh). →
   Every callback is answered FIRST, then the work happens.
7. **Checker credentials over plain HTTP** — `http://...:8080` sends
   the paid API key unencrypted. → Kept the same endpoint (the API
   only serves HTTP), but the key now lives in env, never in source.
   Switch to `https` in `CHECKER_URL` if the provider ever offers it.

## Medium bugs (fixed)

8. **Broadcast was a sync loop with no 429 handling** — 0.05s sleep,
   one flood-wait kills the run, no progress. → Background task,
   progress edits, `TelegramRetryAfter` respected + retried.
9. **Markdown injection in broadcast** — raw user text with
    `parse_mode="Markdown"` breaks on `*`/`_` and fails the send. →
    HTML parse mode + `html.escape`.
10. **No limits** — unlimited numbers per request, no file-size cap,
    no cooldown, and the bot worked in groups (anyone could spend
    the sender's points). → Private-chat only, max 100/batch,
    max 5 MB file, E.164 validation (10–15 digits).
11. **Dedupe before normalising** — `+880...` and `880...` counted
    as two numbers and charged twice. → Normalise to `+digits`
    first, then dedupe.
12. **No logging, bare `except:` everywhere** — failures were
    invisible. → `logging` everywhere; background tasks log loudly
    and keep running; check failures refund instead of vanishing.
13. **Result file name collisions + leaks** — `result_{uid}_{time}.txt`
    in the working dir; a failed send left the file behind. →
    In-memory `BufferedInputFile`, nothing touches disk.
14. **`.txt` check was case-sensitive, `file_name=None` crashed** —
    the check sat outside the `try`. → Case-insensitive, guarded.
15. **No ban system, no payment flow, no transaction history** —
    a "paid bot" with no way to buy points and no way to stop abuse.
    → Buy Points (bKash/Nagad + admin approve), `/ban`/`/unban`,
    Admin Panel.
16. **No `requirements.txt`, no deploy config** — added
    `requirements.txt`, `.env.example`, `.gitignore`, `runtime.txt`
    (Python 3.12.7), `render.yaml`.

## New in the rebuild

- aiogram 3.34 (same stack as the main HeroSMS bot) — async,
  per-user locks, 2s debounce buffer via asyncio tasks.
- Full new look: every button coloured by meaning — buy/bonus/
  confirm green (success), cancel/ban/reject red (danger), rest
  blue (primary) — + animated premium emoji on every inline
  button (same verified ID table as the main bot).
- Live progress bar (`██████░░░░ 12/50`) while checking, parallel
  checker chunks (5 at a time), per-chunk timeout.
- Report: per-status counts (Fresh/Registered/Banned/Locked/Failed),
  Fresh first, refund line, Text/TXT/CSV output, "Fresh Numbers
  (.txt)" download button.
- Daily bonus with streak (+1/day, max +5), atomic claim.
- Admin Panel inline menu (Stats, Payments) + commands.
- Health server on `GET /` so Render never fails the deploy check.
