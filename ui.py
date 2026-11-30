"""Message cards for the checker bot.

Design rules (same as the main bot):
  * <tg-emoji> tags work ONLY in message text, never in buttons.
    The inner text MUST be a real emoji or Telegram rejects the
    message with ENTITY_TEXT_INVALID.
  * Buttons get their animated icon via icon_custom_emoji_id
    (see keyboards.py) with clean plain text.
  * Message text has no colour in Telegram — the <blockquote>
    bar is the only coloured element, used on the welcome card.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from checker import BANNED, FAILED, FRESH, LOCKED, REGISTERED

BD_TZ = ZoneInfo("Asia/Dhaka")

# NOTE: an ID is only proven by seeing it render in Telegram. If any
# icon ever shows blank in the app, tell me which button — that one
# ID gets swapped. The fallback emoji inside each <tg-emoji> tag is
# what Telegram shows instead, so messages never break.
# IDs are from the published curated list at
# github.com/abbosahmad/telegram-premium-emojis (RestrictedEmoji
# colourful pack + TgAndroidIcons flat pack), plus the original
# verified IDs where those packs have no match. Never invent one.
EMOJI_IDS = {
    "user": "5373012449597335010",      # RestrictedEmoji 👤 colourful
    "id": "5422683699130933153",        # RestrictedEmoji 🪪 colourful
    "clock": "5451732530048802485",     # RestrictedEmoji ⏳ timer
    "chart": "5431577498364158238",     # RestrictedEmoji 📊 colourful
    "tick": "5427009714745517609",      # RestrictedEmoji ✅ colourful
    "cross": "5465665476971471368",     # RestrictedEmoji ❌ error
    "warn": "5258474669769497337",      # TgAndroidIcons ⚠️ warning
    "card": "5258260149037965799",      # TgAndroidIcons 💳 card
    "box": "5199749070830197566",       # RestrictedEmoji 🎁 gift / buy
    "plane": "5445284980978621387",     # RestrictedEmoji 🚀 colourful
    "back": "5877536313623711363",      # TgAndroidIcons ⬅️ back arrow
    "home": "5807868868886009920",      # TgAndroidIcons 🏠 home
    "diamond": "5471952986970267163",   # RestrictedEmoji 💎 colourful
    "refresh": "5260687119092817530",   # TgAndroidIcons 🔄 refresh
    "trash": "5258130763148172425",     # TgAndroidIcons 🗑 trash
    "settings": "5258420634785947640",  # TgAndroidIcons ⚙️ settings
    "sparkles": "5472164874886846699",  # RestrictedEmoji ✨ colourful
    "coin": "5379600444098093058",      # RestrictedEmoji 🪙 colourful
    "fire": "5420315771991497307",      # RestrictedEmoji 🔥 colourful
    "star": "5435957248314579621",      # RestrictedEmoji ⭐️ colourful
    "flag": "5294010206974397371",      # 🇨🇴 Colombia (original)
    "key": "5193070340850327783",       # 🔑 API key (original)
    "lock": "6334379984760604198",      # 🔒 locked (original)
    "ban": "5280803324273115630",       # 🚫 ban (original)
    "siren": "5395695537687123235",     # 🚨 alert (original)
    "trophy": "5409008750893734809",     # RestrictedEmoji 🏆 trophy
    "celebration": "5436040291507247633",  # RestrictedEmoji 🎉 party
    "crown": "5467406098367521267",       # RestrictedEmoji 👑 crown
    "energy": "5431449001532594346",      # RestrictedEmoji ⚡️ energy
}

_FALLBACK = {
    "user": "👤", "id": "🪪", "flag": "🇨🇴", "clock": "⏳",
    "chart": "📊", "tick": "✅", "cross": "❌", "warn": "⚠️",
    "card": "💳", "box": "🎁", "key": "🔑", "lock": "🔒",
    "ban": "🚫", "plane": "🚀", "siren": "🚨",
    "back": "⬅️", "home": "🏠", "diamond": "💎",
    "refresh": "🔄", "trash": "🗑️", "settings": "⚙️",
    "sparkles": "✨", "coin": "🪙", "fire": "🔥", "star": "⭐️",
    "trophy": "🏆", "celebration": "🎉", "crown": "👑", "energy": "⚡️",
}


def tg(name: str) -> str:
    eid = EMOJI_IDS[name]
    return f'<tg-emoji emoji-id="{eid}">{_FALLBACK[name]}</tg-emoji>'


EMOJI_USER = tg("user")
EMOJI_ID = tg("id")
EMOJI_CLOCK = tg("clock")
EMOJI_CHART = tg("chart")
EMOJI_TICK = tg("tick")
EMOJI_CROSS = tg("cross")
EMOJI_WARN = tg("warn")
EMOJI_CARD = tg("card")
EMOJI_BOX = tg("box")
EMOJI_KEY = tg("key")
EMOJI_LOCK = tg("lock")
EMOJI_BAN = tg("ban")
EMOJI_PLANE = tg("plane")
EMOJI_SIREN = tg("siren")
EMOJI_BACK = tg("back")
EMOJI_HOME = tg("home")
EMOJI_DIAMOND = tg("diamond")
EMOJI_REFRESH = tg("refresh")
EMOJI_TRASH = tg("trash")
EMOJI_SETTINGS = tg("settings")
EMOJI_SPARKLES = tg("sparkles")
EMOJI_COIN = tg("coin")
EMOJI_FIRE = tg("fire")
EMOJI_STAR = tg("star")
EMOJI_TROPHY = tg("trophy")
EMOJI_CELEBRATION = tg("celebration")
EMOJI_CROWN = tg("crown")
EMOJI_ENERGY = tg("energy")

DIV = "━━━━━━━━━━━━━━━━━━━━"

STATUS_ICON = {
    FRESH: EMOJI_TICK,
    REGISTERED: EMOJI_CROSS,
    BANNED: EMOJI_BAN,
    LOCKED: EMOJI_LOCK,
    FAILED: EMOJI_WARN,
}


def welcome_text(user_id: int, points_text: str, is_admin: bool = False) -> str:
    admin_line = f"\n{EMOJI_CROWN} <b>Admin</b> — unlimited points" if is_admin else ""
    return (
        f"<blockquote>{EMOJI_PLANE} <b>Telegram Number Checker</b></blockquote>\n"
        f"{EMOJI_USER} <b>ID:</b> <code>{user_id}</code>\n"
        f"{EMOJI_COIN} <b>Balance:</b> <b>{points_text}</b> points{admin_line}\n"
        f"\n"
        f"{EMOJI_SPARKLES} <b>How to use:</b>\n"
        f"Send numbers directly, or upload a <code>.txt</code> file.\n"
        f"Cost: <b>1 point</b> per successful check — failed checks are refunded."
    )


def progress_bar(done: int, total: int, width: int = 10) -> str:
    """Smooth progress bar for the checking message."""
    if total <= 0:
        return "░" * width
    filled = int(done / total * width)
    return "█" * filled + "░" * (width - filled)


def profile_text(user_id: int, points_text: str, fmt: str, view: str,
                 streak: int = 0) -> str:
    fmt_str = {"text": "Text Message", "txt": ".txt File",
               "csv": ".csv File"}.get(fmt, "Text Message")
    view_str = "Fresh Only" if view == "fresh" else "Show All"
    lines = [
        f"{EMOJI_USER} <b>Profile</b>",
        DIV,
        "",
        f"{EMOJI_ID} <b>ID:</b> <code>{user_id}</code>",
        f"{EMOJI_COIN} <b>Balance:</b> <b>{points_text}</b> points",
        f"{EMOJI_FIRE} <b>Bonus Streak:</b> <b>{streak}</b> day(s)",
        f"{EMOJI_SETTINGS} <b>Output:</b> <b>{fmt_str}</b>",
        f"{EMOJI_SPARKLES} <b>View:</b> <b>{view_str}</b>",
    ]
    return "\n".join(lines)


def settings_text() -> str:
    return (
        f"{EMOJI_SETTINGS} <b>Output Settings</b>\n"
        f"Choose how you want to receive results.\n"
        f"\n"
        f"Format: text message, <code>.txt</code> file or <code>.csv</code> file.\n"
        f"View: show everything, or Fresh numbers only."
    )


def report_text(results: dict, balance_text: str, refunded: int = 0) -> str:
    """The check report, max-pro edition: blockquote header with the
    Fresh rate + a visual bar, per-status counts, Fresh numbers in
    full, every other status grouped with its numbers (capped at 10
    per group, with a "+N more" line), then balance / refund / time
    in BD time. Tap any number to copy it."""
    total = len(results)
    counts = {k: 0 for k in (FRESH, REGISTERED, BANNED, LOCKED, FAILED)}
    for s in results.values():
        counts[s] = counts.get(s, 0) + 1
    fresh = counts[FRESH]
    rate = int(fresh / total * 100) if total else 0
    checked_at = datetime.now(BD_TZ).strftime("%d-%m-%Y %I:%M %p")
    order = {FRESH: 0, REGISTERED: 1, BANNED: 2, LOCKED: 3, FAILED: 4}
    group_label = {
        FRESH: f"{EMOJI_TICK} Fresh",
        REGISTERED: f"{EMOJI_CROSS} Registered",
        BANNED: f"{EMOJI_BAN} Banned",
        LOCKED: f"{EMOJI_LOCK} Locked",
        FAILED: f"{EMOJI_WARN} Failed",
    }
    lines = [
        f"<blockquote>{EMOJI_CHART} <b>System Report</b> — "
        f"<b>{rate}% Fresh</b></blockquote>",
        f"{progress_bar(fresh, total, width=12)}  "
        f"<b>{fresh}/{total}</b> fresh",
        "",
        f"{EMOJI_TICK} <b>Fresh:</b> <b>{fresh}</b>   "
        f"{EMOJI_CROSS} <b>Registered:</b> <b>{counts[REGISTERED]}</b>",
        f"{EMOJI_BAN} <b>Banned:</b> <b>{counts[BANNED]}</b>   "
        f"{EMOJI_LOCK} <b>Locked:</b> <b>{counts[LOCKED]}</b>",
        f"{EMOJI_WARN} <b>Failed:</b> <b>{counts[FAILED]}</b>   "
        f"{EMOJI_BOX} <b>Total:</b> <b>{total}</b>",
    ]
    grouped: dict[str, list[str]] = {}
    for num, status in sorted(results.items(),
                              key=lambda kv: order.get(kv[1], 9)):
        grouped.setdefault(status, []).append(num)
    for status in (FRESH, REGISTERED, BANNED, LOCKED, FAILED):
        nums = grouped.get(status)
        if not nums:
            continue
        lines += ["", f"<b>{group_label[status]} — {len(nums)}</b>"]
        # Fresh numbers are the value: show them all. Other groups
        # are capped so a 100-number batch never floods the chat.
        shown = nums if status == FRESH else nums[:10]
        for num in shown:
            lines.append(f"<code>{num}</code>  {STATUS_ICON[status]}")
        if len(nums) > len(shown):
            lines.append(f"<i>…and {len(nums) - len(shown)} more</i>")
    lines += [
        "",
        DIV,
        f"{EMOJI_COIN} <b>Balance:</b> <b>{balance_text}</b> points",
    ]
    if refunded:
        lines.append(
            f"{EMOJI_REFRESH} <i>Refunded {refunded} point(s) — "
            f"failed checks are free.</i>")
    lines.append(
        f"{EMOJI_CLOCK} <i>Checked at {checked_at} BD Time — "
        f"tap any number to copy it.</i>")
    return "\n".join(lines)


def report_file_text(results: dict, balance_text: str,
                     refunded: int = 0) -> str:
    """Plain-text version of the report (for .txt export)."""
    total = len(results)
    counts = {k: 0 for k in (FRESH, REGISTERED, BANNED, LOCKED, FAILED)}
    for s in results.values():
        counts[s] = counts.get(s, 0) + 1
    order = {FRESH: 0, REGISTERED: 1, BANNED: 2, LOCKED: 3, FAILED: 4}
    label = {FRESH: "[FRESH]", REGISTERED: "[REGISTERED]",
             BANNED: "[BANNED]", LOCKED: "[LOCKED]", FAILED: "[FAILED]"}
    lines = [
        "SYSTEM REPORT",
        "--------------------------",
        f"Total: {total} | Fresh: {counts[FRESH]} | "
        f"Registered: {counts[REGISTERED]} | Banned: {counts[BANNED]} | "
        f"Locked: {counts[LOCKED]} | Failed: {counts[FAILED]}",
        "",
    ]
    prev_group = None
    for num, status in sorted(results.items(),
                              key=lambda kv: order.get(kv[1], 9)):
        group = "fresh" if status == FRESH else "rest"
        if prev_group == "fresh" and group == "rest":
            lines.append("")
        lines.append(f"{num}  {label[status]}")
        prev_group = group
    lines += ["", "--------------------------",
              f"Balance: {balance_text} points"]
    if refunded:
        lines.append(f"Refunded {refunded} point(s) — failed checks are free.")
    return "\n".join(lines)


def report_csv_text(results: dict) -> str:
    """CSV export: number,status."""
    order = {FRESH: 0, REGISTERED: 1, BANNED: 2, LOCKED: 3, FAILED: 4}
    lines = ["number,status"]
    for num, status in sorted(results.items(),
                              key=lambda kv: order.get(kv[1], 9)):
        lines.append(f"{num},{status}")
    return "\n".join(lines) + "\n"


def buy_points_text(bkash: str, nagad: str, rate: int) -> str:
    lines = [
        f"{EMOJI_DIAMOND} <b>Buy Points</b>",
        DIV,
        "",
        f"{EMOJI_COIN} <b>Rate:</b> {rate} point per ৳1",
        "",
        f"{EMOJI_SPARKLES} <b>How it works:</b>",
        f"1. Send money via bKash or Nagad.",
        f"2. Send the TrxID here.",
        f"3. Admin approves — points are added instantly.",
        "",
    ]
    if bkash:
        lines.append(f"{EMOJI_CARD} <b>bKash (Send Money):</b> <code>{bkash}</code>")
    if nagad:
        lines.append(f"{EMOJI_CARD} <b>Nagad (Send Money):</b> <code>{nagad}</code>")
    if not bkash and not nagad:
        lines.append(
            f"{EMOJI_WARN} <i>Payment numbers are not set yet — "
            f"ask the admin to set BKASH_NUMBER / NAGAD_NUMBER.</i>")
    return "\n".join(lines)


def payment_request_text(payment: dict) -> str:
    return (
        f"{EMOJI_DIAMOND} <b>New Payment Request</b>\n"
        f"{DIV}\n"
        f"\n"
        f"{EMOJI_USER} <b>User:</b> <code>{payment['user_id']}</code>\n"
        f"{EMOJI_CARD} <b>Method:</b> <b>{payment['method']}</b>\n"
        f"{EMOJI_COIN} <b>Amount:</b> ৳{payment['amount_taka']} "
        f"→ <b>{payment['points']}</b> points\n"
        f"{EMOJI_KEY} <b>TrxID:</b> <code>{payment['trxid']}</code>\n"
        f"{EMOJI_ID} <b>Payment ID:</b> <code>{payment['id']}</code>"
    )


def admin_stats_text(stats: dict) -> str:
    return (
        f"{EMOJI_CHART} <b>Admin Stats</b>\n"
        f"{DIV}\n"
        f"\n"
        f"{EMOJI_USER} <b>Total Users:</b> <b>{stats['users']}</b>\n"
        f"{EMOJI_COIN} <b>Points in Market:</b> <b>{stats['points']}</b>\n"
        f"{EMOJI_TICK} <b>Total Checks:</b> <b>{stats['checks']}</b>\n"
        f"{EMOJI_DIAMOND} <b>Pending Payments:</b> <b>{stats['pending_payments']}</b>\n"
        f"{EMOJI_BAN} <b>Banned Users:</b> <b>{stats['banned']}</b>"
    )
