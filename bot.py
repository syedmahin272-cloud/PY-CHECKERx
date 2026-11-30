"""Telegram validity checker bot — entry point. NO database.

Polling + a tiny aiohttp health server (Render needs a port bound).
Start:  python bot.py

Secrets come from the environment only — never from this file.
Points/settings live in data.json (see store.py). No DATABASE_URL.
"""
import asyncio
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

import handlers
from store import Store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
PORT = int(os.environ.get("PORT", "10000") or 10000)


async def _health(request: web.Request) -> web.Response:
    return web.Response(text="Checker Bot is running!")


async def start_web_server() -> None:
    """Bind Render's PORT before anything else, so deploys never
    fail the health check."""
    app = web.Application()
    app.router.add_get("/", _health)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    log.info("Health server listening on port %s", PORT)


async def main() -> None:
    if not BOT_TOKEN or ":" not in BOT_TOKEN:
        raise RuntimeError(
            "BOT_TOKEN is not set (or looks wrong). Set it in "
            "Render > Environment — never commit it to GitHub.")
    for var in ("CHECKER_URL", "CHECKER_AUTH", "CHECKER_API_KEY"):
        if not os.environ.get(var):
            raise RuntimeError(
                f"{var} is not set. The checker cannot work without it.")

    await start_web_server()

    store = Store()
    log.info("Store loaded (%d users)", len(store.data["users"]))

    # FIX (2026-12-01): every message in this bot is written in HTML
    # (<b>, <code>, <blockquote>, <tg-emoji>). Without a default
    # parse mode Telegram shows those tags as literal text — the
    # /start card came out as raw "<blockquote><tg-emoji ...>".
    # Setting it once here makes every send/edit render properly.
    bot = Bot(token=BOT_TOKEN,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(handlers.router)

    log.info("Starting Telegram bot polling...")
    try:
        # store/bot are injected into every handler that declares them.
        await dp.start_polling(bot, store=store, allowed_updates=[
            "message", "callback_query"])
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
