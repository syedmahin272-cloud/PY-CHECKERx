"""Telegram number validity checker client.

Fixes vs the original file:
  * POST, not GET with a JSON body (many servers/proxies drop GET
    bodies, so checks silently came back empty).
  * Exact status classification. The original matched raw SUBSTRINGS
    ("ok", "0", "valid", "free" ...), so "invalid" counted as Fresh
    (it contains "valid"), "flood_wait_30" counted as Fresh (it
    contains "0") and "not_ready" counted as Fresh (it contains
    "ready"). Here the status is split into TOKENS first — "invalid"
    is one token, never "valid" — and anything unknown maps to
    "failed", never to Fresh. A wrong Fresh is the worst mistake a
    paid checker can make, so unknown is always failed.
  * Retries with backoff + a per-chunk timeout, chunks run in
    parallel (bounded), and a live progress callback so the user
    sees the check moving instead of a stuck spinner.
"""
import asyncio
import logging
import os
import re

import aiohttp

log = logging.getLogger(__name__)

CHECKER_URL = os.environ.get("CHECKER_URL", "")
CHECKER_AUTH = os.environ.get("CHECKER_AUTH", "")
CHECKER_API_KEY = os.environ.get("CHECKER_API_KEY", "")

CHUNK_SIZE = 10
MAX_CONCURRENT_CHUNKS = 5
CHECK_TIMEOUT = float(os.environ.get("CHECK_TIMEOUT", "20"))
MAX_RETRIES = 3

# status keys used everywhere in the bot
FRESH = "fresh"
REGISTERED = "registered"
BANNED = "banned"
LOCKED = "locked"
FAILED = "failed"

LABELS = {
    FRESH: "Fresh",
    REGISTERED: "Registered",
    BANNED: "Banned",
    LOCKED: "Locked",
    FAILED: "Check Failed",
}

# Exact whole-value matches (after lowercasing + stripping).
_EXACT = {
    # fresh — the number is NOT on Telegram
    "phone_number_unoccupied": FRESH,
    "unoccupied": FRESH,
    "not_registered": FRESH,
    "not_occupied": FRESH,
    "unregistered": FRESH,
    "free": FRESH,
    "available": FRESH,
    "fresh": FRESH,
    # registered — the number IS on Telegram
    "phone_number_occupied": REGISTERED,
    "occupied": REGISTERED,
    "registered": REGISTERED,
    "taken": REGISTERED,
    "used": REGISTERED,
    # banned
    "banned": BANNED,
    "blocked": BANNED,
    "ban": BANNED,
    # locked / needs password / flood-wait
    "flood": LOCKED,
    "locked": LOCKED,
    "lock": LOCKED,
    "restricted": LOCKED,
    "has_password": LOCKED,
    "2fa": LOCKED,
    "password": LOCKED,
    # failed — never Fresh
    "invalid": FAILED,
    "error": FAILED,
    "unknown": FAILED,
    "": FAILED,
}


def classify(raw) -> str:
    """Map one checker result value to a status key.

    The checker returns either a boolean (True = occupied) or a
    string such as "phone_number_unoccupied" / "flood_wait_30".
    Token matching (split on non-alphanumerics) is used instead of
    substring matching, so "invalid" can never match "valid".
    """
    if raw is None:
        return FAILED
    if isinstance(raw, bool):
        return REGISTERED if raw else FRESH
    s = str(raw).strip().lower()
    if s in _EXACT:
        return _EXACT[s]
    # Number-like values: "0" = free, "1" = occupied (only when the
    # whole value is just the digit — never a substring of "30").
    if s == "0":
        return FRESH
    if s == "1":
        return REGISTERED

    tokens = set(re.split(r"[^a-z0-9]+", s))
    tokens.discard("")
    if not tokens:
        return FAILED
    # Explicit negatives first — these must never become Fresh.
    if "invalid" in tokens or "error" in tokens:
        return FAILED
    if "unoccupied" in tokens:
        return FRESH
    if "not" in tokens and ("registered" in tokens or "occupied" in tokens):
        return FRESH
    if "occupied" in tokens or "registered" in tokens:
        return REGISTERED
    if "banned" in tokens or "blocked" in tokens:
        return BANNED
    if ({"flood", "locked", "lock", "restricted", "password", "2fa", "wait"}
            & tokens):
        return LOCKED
    if ({"fresh", "free", "available"} & tokens):
        return FRESH
    if "true" in tokens:
        return REGISTERED
    if "false" in tokens:
        return FRESH
    return FAILED


class CheckerError(Exception):
    """The checker API could not be reached or answered unusably."""


async def _check_chunk(session: aiohttp.ClientSession,
                       numbers: list[str]) -> dict[str, str]:
    """POST one chunk (<=10 numbers). Retries transient failures.
    Returns {number: status_key}; a chunk that never answers maps
    every number to "failed" instead of raising."""
    payload = {"auth": CHECKER_AUTH, "api_key": CHECKER_API_KEY,
               "phone_numbers": numbers}
    last_exc: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with session.post(CHECKER_URL, json=payload,
                                    timeout=aiohttp.ClientTimeout(
                                        total=CHECK_TIMEOUT)) as resp:
                if resp.status != 200:
                    raise CheckerError(f"HTTP {resp.status}")
                data = await resp.json()
            if str(data.get("status")) != "200":
                raise CheckerError(
                    f"API status {data.get('status')!r}")
            result_obj = data.get("result_obj") or {}
            out: dict[str, str] = {}
            for num in numbers:
                raw = result_obj.get(num)
                if raw is None:
                    raw = result_obj.get(num.lstrip("+"))
                out[num] = classify(raw) if raw is not None else FAILED
            return out
        except (aiohttp.ClientError, asyncio.TimeoutError,
                CheckerError, ValueError) as e:
            last_exc = e
            log.warning("checker chunk attempt %d/%d failed: %s",
                        attempt, MAX_RETRIES, e)
            if attempt < MAX_RETRIES:
                await asyncio.sleep(1 * attempt)
    log.error("checker chunk failed after %d attempts: %s",
              MAX_RETRIES, last_exc)
    return {num: FAILED for num in numbers}


async def check_numbers(numbers: list[str],
                        progress_cb=None) -> dict[str, str]:
    """Check numbers in parallel chunks of 10.

    progress_cb, if given, is awaited as progress_cb(done, total)
    after every finished chunk. Returns {number: status_key} for
    every input number, in input order."""
    if not CHECKER_URL or not CHECKER_AUTH or not CHECKER_API_KEY:
        raise RuntimeError(
            "Checker is not configured: set CHECKER_URL, CHECKER_AUTH and "
            "CHECKER_API_KEY in the environment.")
    chunks = [numbers[i:i + CHUNK_SIZE]
              for i in range(0, len(numbers), CHUNK_SIZE)]
    total = len(numbers)
    done = 0
    results: dict[str, str] = {}
    sem = asyncio.Semaphore(MAX_CONCURRENT_CHUNKS)

    async def run(session: aiohttp.ClientSession,
                  chunk: list[str]) -> dict[str, str]:
        nonlocal done
        async with sem:
            out = await _check_chunk(session, chunk)
        done += len(chunk)
        if progress_cb is not None:
            try:
                await progress_cb(done, total)
            except Exception:
                log.exception("progress callback failed")
        return out

    # One shared session for all chunks (aiohttp sessions are safe
    # for concurrent requests); a failed chunk never closes it.
    async with aiohttp.ClientSession() as session:
        outs = await asyncio.gather(
            *(run(session, c) for c in chunks))
    for out in outs:
        results.update(out)
    # Preserve input order for the report.
    return {num: results.get(num, FAILED) for num in numbers}
