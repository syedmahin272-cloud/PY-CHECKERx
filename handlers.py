"""Handlers for the Telegram validity checker bot — NO database.

Storage is a JSON file (store.py): points, settings, bans and
payments live in memory and are saved atomically. No DATABASE_URL,
no Postgres, nothing to configure for storage.

Design notes:
  * Every callback is ANSWERED FIRST, then the work happens —
    Telegram only stops the button spinner on answer.
  * Private chats only: in a group anyone could spend the sender's
    points. Banned users get one line and nothing else.
  * Points: the full batch is deducted up front, the check runs, and
    every FAILED check is refunded automatically. A failed check
    never costs the user a point.
  * Number input is debounced 2s: fast pastes land in one batch.
    Checks for one user run one at a time (per-user lock) so two
    batches can never overdraw the same balance.
"""
import asyncio
import html
import logging
import os
import re
from datetime import date
from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.exceptions import (TelegramBadRequest, TelegramForbiddenError,
                                TelegramRetryAfter)
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (BufferedInputFile, CallbackQuery, Message,
                         ReplyKeyboardRemove)

import checker
import keyboards as kb
import ui
from states import (AdminStates, BroadcastStates, BuyPointsStates,
                    SendPointsStates)
from store import Store

log = logging.getLogger(__name__)
router = Router()

BD_TZ = ZoneInfo("Asia/Dhaka")

ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or 0)
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "@admin")
BKASH_NUMBER = os.environ.get("BKASH_NUMBER", "")
NAGAD_NUMBER = os.environ.get("NAGAD_NUMBER", "")
POINTS_PER_TAKA = int(os.environ.get("POINTS_PER_TAKA", "1") or 1)
DAILY_BONUS = int(os.environ.get("DAILY_BONUS", "5") or 5)
MAX_BATCH = int(os.environ.get("MAX_BATCH", "100") or 100)
MAX_FILE_MB = int(os.environ.get("MAX_FILE_MB", "5") or 5)
MIN_BUY_TAKA = int(os.environ.get("MIN_BUY_TAKA", "10") or 10)

# The store is created in bot.py and injected into handlers as `store`.
user_buffers: dict[int, dict] = {}
user_locks: dict[int, asyncio.Lock] = {}
last_results: dict[int, dict] = {}

_NUMBER_RE = re.compile(r"(?<!\d)\+?\d{10,15}(?!\d)")


# ---------------------------------------------------------------- helpers
def _is_admin(user_id: int) -> bool:
    return bool(ADMIN_ID) and user_id == ADMIN_ID


def _points_text(points: int, user_id: int) -> str:
    if _is_admin(user_id):
        return "Unlimited"
    return f"{points:,}"


def extract_numbers(text: str) -> list[str]:
    """Find phone numbers, normalise to +digits, dedupe keeping order.
    10-15 digits only (E.164) — dates, order IDs and 7-digit junk
    are ignored, and a 16-digit run is never sliced in half."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in _NUMBER_RE.findall(text or ""):
        digits = re.sub(r"\D", "", raw)
        if not (10 <= len(digits) <= 15):
            continue
        num = "+" + digits
        if num not in seen:
            seen.add(num)
            out.append(num)
    return out


async def _guard(message: Message, store: Store) -> bool:
    """True when the message may proceed. Private chat + not banned."""
    if message.chat.type != "private":
        await message.answer(
            f"{ui.EMOJI_WARN} <i>This bot only works in private chat.</i>")
        return False
    if store.is_banned(message.from_user.id):
        await message.answer(
            f"{ui.EMOJI_BAN} <i>You are banned from this bot.</i>")
        return False
    return True


async def _guard_callback(call: CallbackQuery, store: Store) -> bool:
    if call.message.chat.type != "private":
        await call.answer("Private chat only.", show_alert=True)
        return False
    if store.is_banned(call.from_user.id):
        await call.answer("You are banned from this bot.", show_alert=True)
        return False
    return True


def _welcome(user_id: int, store: Store) -> tuple[str, object]:
    points = store.get_points(user_id)
    return (ui.welcome_text(user_id, _points_text(points, user_id),
                            _is_admin(user_id)),
            kb.main_menu(_is_admin(user_id)))


# ------------------------------------------------------------------ start
@router.message(Command("start"))
async def cmd_start(message: Message, store: Store, state: FSMContext):
    await state.clear()
    if not await _guard(message, store):
        return
    store.user(message.from_user.id)
    # FIX (2026-12-01): the OLD bot (bot__3.py) sent a reply keyboard
    # (Profile / Send Points / Daily Bonus / Output Settings). Telegram
    # keeps a reply keyboard until a bot removes it, so it stayed
    # stuck under the chat even after the new bot took over. Send one
    # removal message and delete it straight away — the keyboard is
    # gone for good and the user never sees the extra message.
    try:
        rm = await message.answer(".", reply_markup=ReplyKeyboardRemove())
        await rm.delete()
    except Exception:
        pass
    text, markup = _welcome(message.from_user.id, store)
    await message.answer(text, reply_markup=markup)


@router.message(Command("help"))
async def cmd_help(message: Message, store: Store):
    if not await _guard(message, store):
        return
    await message.answer(
        f"{ui.EMOJI_PLANE} <b>Help</b>\n"
        f"{ui.DIV}\n\n"
        f"Send numbers as text, or upload a <code>.txt</code> file.\n"
        f"Cost: <b>1 point</b> per successful check — failed checks are refunded.\n\n"
        f"<b>Commands:</b>\n"
        f"/start — main menu\n"
        f"/profile — your balance &amp; settings\n"
        f"/daily — claim the daily bonus\n"
        f"/buy — buy points\n"
        f"/cancel — cancel what you are doing")


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(f"{ui.EMOJI_TICK} Cancelled.")


@router.message(Command("profile"))
async def cmd_profile(message: Message, store: Store):
    if not await _guard(message, store):
        return
    u = store.user(message.from_user.id)
    settings = store.get_settings(message.from_user.id)
    await message.answer(
        ui.profile_text(message.from_user.id,
                        _points_text(u["points"], message.from_user.id),
                        settings["format"], settings["view_mode"],
                        int(u["streak"])),
        reply_markup=kb.back_to_main_menu())


# ------------------------------------------------------------- main menu
@router.callback_query(F.data == "menu:main")
async def cb_menu_main(call: CallbackQuery, store: Store,
                       state: FSMContext):
    await call.answer()
    await state.clear()
    if not await _guard_callback(call, store):
        return
    text, markup = _welcome(call.from_user.id, store)
    try:
        await call.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest:
        pass


@router.callback_query(F.data == "menu:profile")
async def cb_menu_profile(call: CallbackQuery, store: Store):
    await call.answer()
    if not await _guard_callback(call, store):
        return
    u = store.user(call.from_user.id)
    settings = store.get_settings(call.from_user.id)
    try:
        await call.message.edit_text(
            ui.profile_text(call.from_user.id,
                            _points_text(u["points"], call.from_user.id),
                            settings["format"], settings["view_mode"],
                            int(u["streak"])),
            reply_markup=kb.back_to_main_menu())
    except TelegramBadRequest:
        pass


@router.callback_query(F.data == "menu:settings")
async def cb_menu_settings(call: CallbackQuery, store: Store):
    await call.answer()
    if not await _guard_callback(call, store):
        return
    settings = store.get_settings(call.from_user.id)
    try:
        await call.message.edit_text(
            ui.settings_text(),
            reply_markup=kb.settings_menu(settings["format"],
                                          settings["view_mode"]))
    except TelegramBadRequest:
        pass


@router.callback_query(F.data.startswith("cfg:"))
async def cb_config(call: CallbackQuery, store: Store):
    # Answer FIRST — otherwise the button spins until the edit lands.
    await call.answer("Saved")
    if not await _guard_callback(call, store):
        return
    _, key, val = call.data.split(":")
    settings = await store.set_settings(
        call.from_user.id,
        **({"format": val} if key == "fmt" else {"view_mode": val}))
    try:
        await call.message.edit_text(
            ui.settings_text(),
            reply_markup=kb.settings_menu(settings["format"],
                                          settings["view_mode"]))
    except TelegramBadRequest as e:
        # "message is not modified" when the user taps the option
        # that is already selected — not an error.
        if "message is not modified" not in str(e):
            raise


# ------------------------------------------------------------ daily bonus
@router.callback_query(F.data == "menu:bonus")
async def cb_menu_bonus(call: CallbackQuery, store: Store, bot: Bot):
    await call.answer("Claiming bonus...")
    if not await _guard_callback(call, store):
        return
    claimed, amount, streak = await store.claim_daily_bonus(
        call.from_user.id, date.today(), DAILY_BONUS)
    if claimed:
        text = (f"{ui.EMOJI_CELEBRATION} <b>Daily Bonus!</b>\n\n"
                f"You got <b>+{amount}</b> points.\n"
                f"{ui.EMOJI_FIRE} Streak: <b>{streak}</b> day(s) — "
                f"come back tomorrow for more.")
    else:
        text = (f"{ui.EMOJI_WARN} You already claimed today's bonus.\n"
                f"Come back tomorrow!")
    try:
        await bot.edit_message_text(text, chat_id=call.message.chat.id,
                                    message_id=call.message.message_id,
                                    reply_markup=kb.back_to_main_menu())
    except TelegramBadRequest:
        pass


@router.message(Command("daily"))
async def cmd_daily(message: Message, store: Store):
    if not await _guard(message, store):
        return
    claimed, amount, streak = await store.claim_daily_bonus(
        message.from_user.id, date.today(), DAILY_BONUS)
    if claimed:
        await message.answer(
            f"{ui.EMOJI_CELEBRATION} <b>Daily Bonus!</b>\n\n"
            f"You got <b>+{amount}</b> points.\n"
            f"{ui.EMOJI_FIRE} Streak: <b>{streak}</b> day(s).")
    else:
        await message.answer(
            f"{ui.EMOJI_WARN} You already claimed today's bonus.")


# ------------------------------------------------------------- send points
@router.callback_query(F.data == "menu:send")
async def cb_menu_send(call: CallbackQuery, store: Store,
                       state: FSMContext):
    await call.answer()
    if not await _guard_callback(call, store):
        return
    await call.message.answer(
        f"{ui.EMOJI_COIN} <b>Send Points</b>\n\n"
        f"Reply with the target user ID and amount, separated by a space.\n"
        f"Example: <code>123456789 50</code>",
        reply_markup=kb.cancel_fsm_menu())
    await state.set_state(SendPointsStates.waiting_input)


@router.callback_query(F.data == "fsm:cancel")
async def cb_fsm_cancel(call: CallbackQuery, state: FSMContext):
    await call.answer("Cancelled")
    await state.clear()
    try:
        await call.message.edit_text(f"{ui.EMOJI_TICK} Cancelled.")
    except TelegramBadRequest:
        pass


@router.message(SendPointsStates.waiting_input)
async def process_send_points(message: Message, store: Store,
                              state: FSMContext, bot: Bot):
    if not await _guard(message, store):
        await state.clear()
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer(
            f"{ui.EMOJI_WARN} Invalid format. Send: "
            f"<code>user_id amount</code> — or tap Cancel.")
        return
    try:
        target_id, amount = int(parts[0]), int(parts[1])
    except ValueError:
        await message.answer(
            f"{ui.EMOJI_WARN} Both values must be numbers.")
        return
    if amount <= 0:
        await message.answer(f"{ui.EMOJI_WARN} Amount must be more than 0.")
        return
    if target_id == message.from_user.id:
        await message.answer(
            f"{ui.EMOJI_WARN} You cannot send points to yourself.")
        return
    ok = await store.transfer_points(message.from_user.id, target_id, amount)
    await state.clear()
    if not ok:
        await message.answer(
            f"{ui.EMOJI_CROSS} <b>Not enough balance.</b>")
        return
    await message.answer(
        f"{ui.EMOJI_TICK} Sent <b>{amount}</b> points to "
        f"<code>{target_id}</code>.")
    try:
        await bot.send_message(
            target_id,
            f"{ui.EMOJI_COIN} You received <b>{amount}</b> points from "
            f"<code>{message.from_user.id}</code>!")
    except Exception:
        pass


# -------------------------------------------------------------- buy points
@router.callback_query(F.data == "menu:buy")
async def cb_menu_buy(call: CallbackQuery, store: Store):
    await call.answer()
    if not await _guard_callback(call, store):
        return
    try:
        await call.message.edit_text(
            ui.buy_points_text(BKASH_NUMBER, NAGAD_NUMBER, POINTS_PER_TAKA),
            reply_markup=kb.buy_methods_menu())
    except TelegramBadRequest:
        pass


@router.message(Command("buy"))
async def cmd_buy(message: Message, store: Store):
    if not await _guard(message, store):
        return
    await message.answer(
        ui.buy_points_text(BKASH_NUMBER, NAGAD_NUMBER, POINTS_PER_TAKA),
        reply_markup=kb.buy_methods_menu())


@router.callback_query(F.data.startswith("buy:"))
async def cb_buy_method(call: CallbackQuery, store: Store,
                        state: FSMContext):
    await call.answer()
    if not await _guard_callback(call, store):
        return
    method = call.data.split(":", 1)[1]
    number = BKASH_NUMBER if method == "bkash" else NAGAD_NUMBER
    if not number:
        # FIX (2026-12-01): a toast alone looks like a dead button —
        # the user taps, nothing visibly happens. Say it in the
        # message itself, with what fixes it. (Usual cause: the
        # BKASH_NUMBER / NAGAD_NUMBER env var is not set on Render.)
        await call.answer("Not set up yet.", show_alert=True)
        try:
            await call.message.edit_text(
                f"{ui.EMOJI_WARN} <b>{method.title()} is not set up.</b>\n\n"
                f"No payment number is configured for {method.title()}.\n"
                f"Set <code>{method.upper()}_NUMBER</code> in the Render "
                f"environment and redeploy, then try again.",
                reply_markup=kb.buy_methods_menu())
        except TelegramBadRequest:
            pass
        return
    await state.update_data(method=method)
    await state.set_state(BuyPointsStates.waiting_amount)
    await call.message.answer(
        f"{ui.EMOJI_CARD} <b>{method.title()}</b> — "
        f"send money to <code>{number}</code>, then tell me the amount.\n\n"
        f"How many Taka did you send? (minimum ৳{MIN_BUY_TAKA})",
        reply_markup=kb.cancel_fsm_menu())


@router.message(BuyPointsStates.waiting_amount)
async def process_buy_amount(message: Message, state: FSMContext):
    try:
        amount = int((message.text or "").strip())
    except ValueError:
        await message.answer(f"{ui.EMOJI_WARN} Send the amount as a number.")
        return
    if amount < MIN_BUY_TAKA:
        await message.answer(
            f"{ui.EMOJI_WARN} Minimum is ৳{MIN_BUY_TAKA}.")
        return
    await state.update_data(amount_taka=amount,
                            points=amount * POINTS_PER_TAKA)
    await state.set_state(BuyPointsStates.waiting_trxid)
    await message.answer(
        f"{ui.EMOJI_KEY} Now send the <b>TrxID</b> of your payment.",
        reply_markup=kb.cancel_fsm_menu())


@router.message(BuyPointsStates.waiting_trxid)
async def process_buy_trxid(message: Message, store: Store,
                            state: FSMContext, bot: Bot):
    trxid = (message.text or "").strip()
    if not trxid or len(trxid) < 4:
        await message.answer(f"{ui.EMOJI_WARN} That TrxID looks too short.")
        return
    data = await state.get_data()
    await state.clear()
    pid = await store.create_payment(message.from_user.id,
                                     data["method"], data["amount_taka"],
                                     data["points"], trxid)
    await message.answer(
        f"{ui.EMOJI_TICK} <b>Request sent!</b>\n\n"
        f"Method: <b>{data['method'].title()}</b>\n"
        f"Amount: ৳{data['amount_taka']} → "
        f"<b>{data['points']}</b> points\n"
        f"TrxID: <code>{html.escape(trxid)}</code>\n\n"
        f"The admin will approve it shortly.")
    if ADMIN_ID:
        try:
            await bot.send_message(
                ADMIN_ID,
                ui.payment_request_text({
                    "id": pid, "user_id": message.from_user.id,
                    "method": data["method"],
                    "amount_taka": data["amount_taka"],
                    "points": data["points"], "trxid": trxid}),
                reply_markup=kb.payment_decide_menu(pid))
        except Exception:
            log.exception("could not notify admin of payment %s", pid)


@router.callback_query(F.data.startswith("pay:"))
async def cb_payment_decide(call: CallbackQuery, store: Store, bot: Bot):
    # Answer FIRST — the admin must see the spinner stop instantly.
    await call.answer("Processing...")
    if call.from_user.id != ADMIN_ID:
        await call.answer("Admin only.", show_alert=True)
        return
    _, action, pid_s = call.data.split(":")
    payment = await store.decide_payment(int(pid_s), action == "approve",
                                         call.from_user.id)
    if payment is None:
        await call.answer("Already decided.", show_alert=True)
        return
    verb = "approved" if action == "approve" else "rejected"
    try:
        await call.message.edit_text(
            f"{ui.EMOJI_TICK if action == 'approve' else ui.EMOJI_CROSS} "
            f"<b>Payment #{payment['id']} {verb}.</b>\n"
            f"User: <code>{payment['user_id']}</code> — "
            f"{payment['points']} points, ৳{payment['amount_taka']} "
            f"({payment['method']}, <code>{payment['trxid']}</code>)")
    except TelegramBadRequest:
        pass
    try:
        if action == "approve":
            await bot.send_message(
                payment["user_id"],
                f"{ui.EMOJI_CELEBRATION} <b>Payment approved!</b>\n"
                f"<b>{payment['points']}</b> points were added to your "
                f"balance.")
        else:
            await bot.send_message(
                payment["user_id"],
                f"{ui.EMOJI_CROSS} Your payment request "
                f"(TrxID <code>{payment['trxid']}</code>) was rejected. "
                f"Contact the admin if this is a mistake.")
    except Exception:
        pass


# ------------------------------------------------------------------ admin
def _admin_panel_text() -> str:
    return (
        f"{ui.EMOJI_CROWN} <b>Admin Panel</b>\n"
        f"{ui.DIV}\n\n"
        f"Tap an option below — everything works from buttons, "
        f"no typing commands.")


@router.callback_query(F.data == "menu:admin")
async def cb_menu_admin(call: CallbackQuery, store: Store):
    await call.answer()
    if call.from_user.id != ADMIN_ID:
        await call.answer("Admin only.", show_alert=True)
        return
    stats = store.admin_stats()
    try:
        await call.message.edit_text(
            _admin_panel_text(),
            reply_markup=kb.admin_menu(stats["pending_payments"]))
    except TelegramBadRequest:
        pass


@router.callback_query(F.data == "admin:stats")
async def cb_admin_stats(call: CallbackQuery, store: Store):
    await call.answer()
    if call.from_user.id != ADMIN_ID:
        return
    stats = store.admin_stats()
    try:
        await call.message.edit_text(
            ui.admin_stats_text(stats),
            reply_markup=kb.admin_menu(stats["pending_payments"]))
    except TelegramBadRequest:
        pass


@router.callback_query(F.data == "admin:payments")
async def cb_admin_payments(call: CallbackQuery, store: Store):
    await call.answer()
    if call.from_user.id != ADMIN_ID:
        return
    pending = store.list_pending_payments()
    if not pending:
        # A toast alone looks like a dead button — show it in the
        # message itself, with the panel still attached.
        try:
            await call.message.edit_text(
                f"{ui.EMOJI_TICK} <b>No pending payments.</b>\n\n"
                f"New payment requests will show up here.",
                reply_markup=kb.admin_menu(0))
        except TelegramBadRequest:
            pass
        return
    for p in pending:
        await call.message.answer(
            ui.payment_request_text(p),
            reply_markup=kb.payment_decide_menu(int(p["id"])))


# ------------------------------------------------- admin button flows
# Every admin action is a button + one short reply. The slash
# commands still work, but nothing in the panel asks for them.
async def _do_addpoint(store: Store, bot: Bot, target_id: int,
                       amount: int) -> tuple[bool, str]:
    """Shared by the button flow and /addpoint. Returns
    (ok, message text)."""
    if amount == 0:
        return False, f"{ui.EMOJI_WARN} Amount cannot be 0."
    new_balance = await store.change_points(target_id, amount)
    if new_balance is None:
        return False, (f"{ui.EMOJI_CROSS} That would take "
                       f"<code>{target_id}</code> below zero.")
    try:
        await bot.send_message(
            target_id,
            f"{ui.EMOJI_COIN} Admin added <b>{amount}</b> points to your "
            f"account!")
    except Exception:
        pass
    return True, (f"{ui.EMOJI_TICK} Balance of <code>{target_id}</code> "
                  f"is now <b>{new_balance}</b> points.")


async def _do_ban(store: Store, target_id: int,
                  reason: str = "") -> str:
    await store.ban_user(target_id)
    suffix = f" — {html.escape(reason)}" if reason else ""
    return f"{ui.EMOJI_BAN} User <code>{target_id}</code> banned{suffix}."


async def _do_unban(store: Store, target_id: int) -> str:
    await store.unban_user(target_id)
    return f"{ui.EMOJI_TICK} User <code>{target_id}</code> unbanned."


def _admin_menu_markup(store: Store):
    return kb.admin_menu(store.admin_stats()["pending_payments"])


@router.callback_query(F.data == "admin:broadcast")
async def cb_admin_broadcast(call: CallbackQuery, state: FSMContext):
    await call.answer()
    if call.from_user.id != ADMIN_ID:
        await call.answer("Admin only.", show_alert=True)
        return
    await state.set_state(BroadcastStates.waiting_text)
    await call.message.answer(
        f"{ui.EMOJI_PLANE} <b>Broadcast</b>\n\n"
        f"Send the announcement text now — it goes to every user.",
        reply_markup=kb.cancel_fsm_menu())


@router.callback_query(F.data == "admin:addpoint")
async def cb_admin_addpoint(call: CallbackQuery, state: FSMContext):
    await call.answer()
    if call.from_user.id != ADMIN_ID:
        await call.answer("Admin only.", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_addpoint_input)
    await call.message.answer(
        f"{ui.EMOJI_COIN} <b>Add Point</b>\n\n"
        f"Send the user ID and amount, separated by a space.\n"
        f"Example: <code>123456789 50</code>",
        reply_markup=kb.cancel_fsm_menu())


@router.callback_query(F.data == "admin:ban")
async def cb_admin_ban(call: CallbackQuery, state: FSMContext):
    await call.answer()
    if call.from_user.id != ADMIN_ID:
        await call.answer("Admin only.", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_ban_input)
    await call.message.answer(
        f"{ui.EMOJI_BAN} <b>Ban User</b>\n\n"
        f"Send the user ID — you can add a reason after it.\n"
        f"Example: <code>123456789 spam</code>",
        reply_markup=kb.cancel_fsm_menu())


@router.callback_query(F.data == "admin:unban")
async def cb_admin_unban(call: CallbackQuery, state: FSMContext):
    await call.answer()
    if call.from_user.id != ADMIN_ID:
        await call.answer("Admin only.", show_alert=True)
        return
    await state.set_state(AdminStates.waiting_unban_input)
    await call.message.answer(
        f"{ui.EMOJI_TICK} <b>Unban User</b>\n\n"
        f"Send the user ID to unban.\n"
        f"Example: <code>123456789</code>",
        reply_markup=kb.cancel_fsm_menu())


@router.message(AdminStates.waiting_addpoint_input)
async def process_admin_addpoint(message: Message, store: Store,
                                 state: FSMContext, bot: Bot):
    if message.from_user.id != ADMIN_ID:
        await state.clear()
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer(
            f"{ui.EMOJI_WARN} Send it as: "
            f"<code>user_id amount</code> — or tap Cancel.")
        return
    try:
        target_id, amount = int(parts[0]), int(parts[1])
    except ValueError:
        await message.answer(
            f"{ui.EMOJI_WARN} Both values must be numbers.")
        return
    await state.clear()
    _, text = await _do_addpoint(store, bot, target_id, amount)
    await message.answer(text, reply_markup=_admin_menu_markup(store))


@router.message(AdminStates.waiting_ban_input)
async def process_admin_ban(message: Message, store: Store,
                            state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        await state.clear()
        return
    parts = (message.text or "").split(maxsplit=1)
    try:
        target_id = int(parts[0])
    except (ValueError, IndexError):
        await message.answer(
            f"{ui.EMOJI_WARN} Send a user ID — or tap Cancel.")
        return
    reason = parts[1].strip() if len(parts) > 1 else ""
    await state.clear()
    text = await _do_ban(store, target_id, reason)
    await message.answer(text, reply_markup=_admin_menu_markup(store))


@router.message(AdminStates.waiting_unban_input)
async def process_admin_unban(message: Message, store: Store,
                              state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        await state.clear()
        return
    try:
        target_id = int((message.text or "").strip())
    except ValueError:
        await message.answer(
            f"{ui.EMOJI_WARN} Send a user ID — or tap Cancel.")
        return
    await state.clear()
    text = await _do_unban(store, target_id)
    await message.answer(text, reply_markup=_admin_menu_markup(store))


@router.message(Command("stats"))
async def cmd_stats(message: Message, store: Store):
    if message.from_user.id != ADMIN_ID:
        return
    await message.answer(ui.admin_stats_text(store.admin_stats()))


@router.message(Command("addpoint"))
async def cmd_addpoint(message: Message, store: Store, bot: Bot):
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split()
    if len(parts) != 3:
        await message.answer("Usage: <code>/addpoint user_id amount</code>")
        return
    try:
        target_id, amount = int(parts[1]), int(parts[2])
    except ValueError:
        await message.answer(f"{ui.EMOJI_WARN} Both values must be numbers.")
        return
    _, text = await _do_addpoint(store, bot, target_id, amount)
    await message.answer(text)


@router.message(Command("ban"))
async def cmd_ban(message: Message, store: Store):
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("Usage: <code>/ban user_id [reason]</code>")
        return
    try:
        target_id = int(parts[1])
    except ValueError:
        await message.answer(f"{ui.EMOJI_WARN} user_id must be a number.")
        return
    reason = parts[2] if len(parts) > 2 else ""
    await message.answer(await _do_ban(store, target_id, reason))


@router.message(Command("unban"))
async def cmd_unban(message: Message, store: Store):
    if message.from_user.id != ADMIN_ID:
        return
    parts = (message.text or "").split()
    if len(parts) != 2:
        await message.answer("Usage: <code>/unban user_id</code>")
        return
    try:
        target_id = int(parts[1])
    except ValueError:
        await message.answer(f"{ui.EMOJI_WARN} user_id must be a number.")
        return
    await message.answer(await _do_unban(store, target_id))


@router.message(Command("payments"))
async def cmd_payments(message: Message, store: Store):
    if message.from_user.id != ADMIN_ID:
        return
    pending = store.list_pending_payments()
    if not pending:
        await message.answer(f"{ui.EMOJI_TICK} No pending payments.")
        return
    for p in pending:
        await message.answer(
            ui.payment_request_text(p),
            reply_markup=kb.payment_decide_menu(int(p["id"])))


async def _run_broadcast(bot: Bot, store: Store, admin_id: int, text: str):
    """Broadcast in the background with progress + 429 handling.
    A single slow user must never stop the rest."""
    user_ids = store.all_user_ids()
    progress = await bot.send_message(
        admin_id,
        f"{ui.EMOJI_PLANE} <b>Broadcasting...</b> 0/{len(user_ids)}")
    sent = failed = 0
    safe = html.escape(text)
    for i, uid in enumerate(user_ids, 1):
        for _ in range(2):
            try:
                await bot.send_message(
                    uid, f"{ui.EMOJI_PLANE} <b>Announcement:</b>\n\n{safe}")
                sent += 1
                break
            except TelegramRetryAfter as e:
                log.warning("broadcast flood-wait %ss for %s",
                            e.retry_after, uid)
                await asyncio.sleep(e.retry_after + 1)
            except (TelegramForbiddenError, TelegramBadRequest):
                failed += 1
                break
            except Exception:
                log.exception("broadcast to %s failed", uid)
                failed += 1
                break
        if i % 25 == 0 or i == len(user_ids):
            try:
                await bot.edit_message_text(
                    f"{ui.EMOJI_PLANE} <b>Broadcasting...</b> {i}/{len(user_ids)}",
                    chat_id=admin_id, message_id=progress.message_id)
            except TelegramBadRequest:
                pass
        await asyncio.sleep(0.05)
    try:
        await bot.edit_message_text(
            f"{ui.EMOJI_TICK} <b>Broadcast complete!</b>\n"
            f"Sent: <b>{sent}</b> | Failed: <b>{failed}</b>",
            chat_id=admin_id, message_id=progress.message_id)
    except TelegramBadRequest:
        pass


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, store: Store, bot: Bot,
                        state: FSMContext):
    if message.from_user.id != ADMIN_ID:
        return
    text = (message.text or "").split(maxsplit=1)
    if len(text) == 2 and text[1].strip():
        await message.answer(f"{ui.EMOJI_PLANE} Broadcast started...")
        asyncio.create_task(_run_broadcast(bot, store, message.from_user.id,
                                           text[1].strip()))
        return
    await state.set_state(BroadcastStates.waiting_text)
    await message.answer("Send the announcement text now.",
                         reply_markup=kb.cancel_fsm_menu())


@router.message(BroadcastStates.waiting_text)
async def process_broadcast_text(message: Message, store: Store, bot: Bot,
                                 state: FSMContext):
    await state.clear()
    await message.answer(f"{ui.EMOJI_PLANE} Broadcast started...")
    asyncio.create_task(_run_broadcast(bot, store, message.from_user.id,
                                       message.text or ""))


# ------------------------------------------------------------ the checking
async def _send_report(bot: Bot, chat_id: int, user_id: int,
                       results: dict, refunded: int,
                       progress_msg_id: int | None, store: Store) -> None:
    """Deliver the report in the user's chosen format. Text mode edits
    the progress message into the report; file modes delete it and
    send a document instead."""
    settings = store.get_settings(user_id)
    fmt = settings["format"]
    balance = store.get_points(user_id)
    balance_text = _points_text(balance, user_id)
    fresh_count = sum(1 for s in results.values() if s == checker.FRESH)
    markup = kb.report_menu(fresh_count > 0)
    last_results[user_id] = results

    if fmt == "text":
        text = ui.report_text(results, balance_text, refunded)
        if len(text) <= 4000 and progress_msg_id:
            try:
                await bot.edit_message_text(text, chat_id=chat_id,
                                            message_id=progress_msg_id,
                                            reply_markup=markup)
                return
            except TelegramBadRequest:
                pass
        if progress_msg_id:
            try:
                await bot.delete_message(chat_id, progress_msg_id)
            except TelegramBadRequest:
                pass
        if len(text) > 4096:
            data = ui.report_file_text(results, balance_text, refunded)
            await bot.send_document(
                chat_id,
                BufferedInputFile(data.encode("utf-8"),
                                  filename="report.txt"),
                caption=f"{ui.EMOJI_CHART} <b>System Report</b> — "
                        f"too long for one message.",
                reply_markup=markup)
        else:
            await bot.send_message(chat_id, text, reply_markup=markup)
        return

    if progress_msg_id:
        try:
            await bot.delete_message(chat_id, progress_msg_id)
        except TelegramBadRequest:
            pass
    if fmt == "csv":
        data = ui.report_csv_text(results)
        fname = "report.csv"
    else:
        data = ui.report_file_text(results, balance_text, refunded)
        fname = "report.txt"
    caption = (f"{ui.EMOJI_CHART} <b>Report Generated</b>\n"
               f"Total: {len(results)} | Fresh: {fresh_count}\n"
               f"Balance: {balance_text}")
    await bot.send_document(
        chat_id, BufferedInputFile(data.encode("utf-8"), filename=fname),
        caption=caption, reply_markup=markup)


async def process_numbers(bot: Bot, store: Store, user_id: int, chat_id: int,
                          numbers: list[str]) -> None:
    """One full check run: balance check → deduct → check → refund
    failures → report. Never raises to the caller — failures are
    logged loudly and the user is told, with points refunded."""
    lock = user_locks.setdefault(user_id, asyncio.Lock())
    async with lock:
        total = len(numbers)
        is_admin = _is_admin(user_id)
        try:
            if not is_admin:
                balance = store.get_points(user_id)
                if balance < total:
                    await bot.send_message(
                        chat_id,
                        f"{ui.EMOJI_CROSS} <b>Not enough balance!</b>\n"
                        f"Need <b>{total}</b>, have <b>{balance}</b>.\n"
                        f"Use /buy to top up, or /daily for free points.")
                    return
                new_balance = await store.change_points(user_id, -total)
                if new_balance is None:
                    await bot.send_message(
                        chat_id,
                        f"{ui.EMOJI_CROSS} <b>Not enough balance!</b>")
                    return

            progress = await bot.send_message(
                chat_id,
                f"{ui.EMOJI_REFRESH} <b>Checking...</b> "
                f"{ui.progress_bar(0, total)} 0/{total}")

            async def on_progress(done: int, total_n: int):
                try:
                    await bot.edit_message_text(
                        f"{ui.EMOJI_REFRESH} <b>Checking...</b> "
                        f"{ui.progress_bar(done, total_n)} "
                        f"{done}/{total_n}",
                        chat_id=chat_id, message_id=progress.message_id)
                except TelegramBadRequest:
                    pass  # message not modified / deleted — harmless

            results = await checker.check_numbers(numbers, on_progress)
            await store.add_checks(user_id, total)

            failed = sum(1 for s in results.values()
                         if s == checker.FAILED)
            refunded = 0
            if failed and not is_admin:
                new_balance = await store.change_points(user_id, failed)
                if new_balance is not None:
                    refunded = failed
                else:
                    log.error("refund of %d points failed for %s",
                              failed, user_id)
            await _send_report(bot, chat_id, user_id, results, refunded,
                               progress.message_id, store)
        except Exception:
            log.exception("check run failed for user %s", user_id)
            # The user already paid — refund the whole batch if we
            # deducted and never delivered a report.
            if not is_admin:
                try:
                    await store.change_points(user_id, total)
                except Exception:
                    log.exception("emergency refund failed for %s", user_id)
            try:
                await bot.send_message(
                    chat_id,
                    f"{ui.EMOJI_WARN} Something went wrong while checking. "
                    f"Your points were refunded — please try again.")
            except Exception:
                pass


def _schedule_check(bot: Bot, store: Store, user_id: int, chat_id: int,
                    numbers: list[str]) -> None:
    """Debounce 2s: fast pastes land in one batch, not many."""
    buf = user_buffers.get(user_id)
    if buf:
        buf["task"].cancel()
        buf["numbers"].extend(numbers)
    else:
        buf = {"numbers": list(numbers)}
        user_buffers[user_id] = buf

    async def _run():
        await asyncio.sleep(2)
        data = user_buffers.pop(user_id, None)
        if not data or not data["numbers"]:
            return
        unique = list(dict.fromkeys(data["numbers"]))
        if len(unique) > MAX_BATCH:
            await bot.send_message(
                chat_id,
                f"{ui.EMOJI_WARN} Only the first {MAX_BATCH} numbers "
                f"will be checked (you sent {len(unique)}).")
            unique = unique[:MAX_BATCH]
        await process_numbers(bot, store, user_id, chat_id, unique)

    async def _safe_run():
        try:
            await _run()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("buffered check failed for %s", user_id)

    buf["task"] = asyncio.create_task(_safe_run())


@router.message(F.text, ~F.text.startswith("/"), StateFilter(None))
async def handle_text_numbers(message: Message, store: Store, bot: Bot):
    if not await _guard(message, store):
        return
    numbers = extract_numbers(message.text)
    if not numbers:
        return  # plain chat text — ignore silently
    store.user(message.from_user.id)
    _schedule_check(bot, store, message.from_user.id, message.chat.id,
                    numbers)


@router.message(F.document, StateFilter(None))
async def handle_document(message: Message, store: Store, bot: Bot):
    if not await _guard(message, store):
        return
    doc = message.document
    name = (doc.file_name or "").lower()
    if not name.endswith(".txt"):
        await message.answer(
            f"{ui.EMOJI_WARN} Only <code>.txt</code> files are allowed.")
        return
    if doc.file_size and doc.file_size > MAX_FILE_MB * 1024 * 1024:
        await message.answer(
            f"{ui.EMOJI_WARN} File is too big (max {MAX_FILE_MB} MB).")
        return
    try:
        file = await bot.get_file(doc.file_id)
        bio = await bot.download_file(file.file_path)
        content = bio.read().decode("utf-8", errors="ignore")
    except Exception:
        log.exception("file download failed")
        await message.answer(f"{ui.EMOJI_WARN} File processing error.")
        return
    numbers = extract_numbers(content)
    if not numbers:
        await message.answer(
            f"{ui.EMOJI_WARN} No valid numbers found in the file.")
        return
    store.user(message.from_user.id)
    unique = list(dict.fromkeys(numbers))
    if len(unique) > MAX_BATCH:
        await message.answer(
            f"{ui.EMOJI_WARN} Only the first {MAX_BATCH} numbers "
            f"will be checked (file had {len(unique)}).")
        unique = unique[:MAX_BATCH]
    await process_numbers(bot, store, message.from_user.id,
                          message.chat.id, unique)


@router.callback_query(F.data == "dl:fresh")
async def cb_download_fresh(call: CallbackQuery, store: Store):
    # Answer FIRST so the button stops spinning instantly.
    await call.answer("Preparing file...")
    if not await _guard_callback(call, store):
        return
    results = last_results.get(call.from_user.id) or {}
    fresh = [n for n, s in results.items() if s == checker.FRESH]
    if not fresh:
        await call.answer("No Fresh numbers in the last report.",
                          show_alert=True)
        return
    data = "\n".join(fresh) + "\n"
    try:
        await call.message.answer_document(
            BufferedInputFile(data.encode("utf-8"),
                              filename="fresh_numbers.txt"),
            caption=f"{ui.EMOJI_TICK} <b>{len(fresh)}</b> Fresh numbers")
    except TelegramBadRequest:
        await call.answer("Could not send the file.", show_alert=True)
