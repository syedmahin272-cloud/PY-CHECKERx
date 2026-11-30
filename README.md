# Telegram Number Validity Checker — no-database edition

A paid Telegram bot that checks whether phone numbers are registered
on Telegram ("Fresh" = free to use), with a points system, Buy Points
with admin approval, daily bonus streaks, and per-status reports.

**No database, no DATABASE_URL.** Points, settings, bans and
payments live in `data.json` (atomic saves, one lock — see
`store.py`). Just set the bot token + checker keys and run.

See `FIXES.md` for every bug found in the original `bot__3.py` and
what changed.

## Features

- **Check numbers** — paste numbers as text (2s debounce batches
  fast pastes) or upload a `.txt` file (max 5 MB, max 100/batch)
- **Exact status classification** — Fresh / Registered / Banned /
  Locked / Check Failed, token-based matching (the original's
  substring matching called `invalid` "Fresh")
- **Points** — 1 point per successful check; failed checks are
  refunded automatically
- **Buy Points** — bKash / Nagad, TrxID, admin Approve/Reject
- **Daily Bonus** — 5 points/day + streak bonus (+1/day, max +5)
- **Send Points** — user to user, atomic transfer
- **Output settings** — Text / TXT / CSV, Show All / Fresh Only
- **Report** — per-status counts, Fresh first, live progress bar,
  "Fresh Numbers (.txt)" download button
- **Admin** — inline Admin Panel (Stats, Payments) + commands
  `/stats`, `/broadcast`, `/addpoint`, `/ban`, `/unban`, `/payments`
- **Design** — every inline button has a colour by meaning
  (buy/bonus/confirm = green, cancel/ban/reject = red, rest = blue)
  + an animated premium emoji; message cards use `<tg-emoji>`

## Files

| File | What it does |
|---|---|
| `bot.py` | Entry point: env check, health server, polling |
| `handlers.py` | All commands, callbacks, FSM flows, the check run |
| `keyboards.py` | Inline menus (colours + premium icons) |
| `ui.py` | Message cards + the animated-emoji ID table |
| `checker.py` | Checker API client (POST, retries, exact mapping) |
| `store.py` | JSON storage (no database) |
| `states.py` | FSM states |
| `requirements.txt` | Pinned deps (aiogram 3.34.0) |

## Deploy (Render)

1. Push this folder to GitHub — **never push `.env` or `data.json`**.
2. Render → New → Blueprint → pick the repo (`render.yaml`).
3. Render → Environment, set the secrets:
   `BOT_TOKEN`, `CHECKER_AUTH`, `CHECKER_API_KEY`,
   `BKASH_NUMBER`, `NAGAD_NUMBER`.
4. Deploy → open the service URL, it should say
   "Checker Bot is running!". Send `/start` to the bot.

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in real values
python bot.py
```

## Config (env)

| Var | Default | Meaning |
|---|---|---|
| `BOT_TOKEN` | — | Bot token from @BotFather |
| `ADMIN_ID` | — | Admin Telegram user ID |
| `CHECKER_URL` / `CHECKER_AUTH` / `CHECKER_API_KEY` | — | Validity checker API |
| `BKASH_NUMBER` / `NAGAD_NUMBER` | empty | Payment numbers (empty = hidden) |
| `POINTS_PER_TAKA` | 1 | Points per ৳1 |
| `MIN_BUY_TAKA` | 10 | Minimum Buy Points amount |
| `DAILY_BONUS` | 5 | Daily bonus base points |
| `MAX_BATCH` | 100 | Max numbers per check |
| `MAX_FILE_MB` | 5 | Max .txt upload size |
| `CHECK_TIMEOUT` | 20 | Seconds per 10-number chunk |

## Note on storage

Points live in `data.json` on the server. Restarts keep the file;
**redeploys reset it** (Render gives each deploy a fresh
filesystem). If points must survive redeploys, a database can be
added back later — the bot logic does not depend on the file.
