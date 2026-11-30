"""Keyboards for the checker bot.

Colour rule (same as the main bot): buy/confirm/add = green
(success), cancel/ban/reject/back = red (danger), everything else
= blue (primary). Never all one colour in a menu.
Every inline button has clean plain text + an animated premium icon
via icon_custom_emoji_id. <tg-emoji> tags do NOT work in buttons.
"""
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from ui import EMOJI_IDS

ICON = EMOJI_IDS


def _inline(text: str, icon: str, style: str = "primary", **kw):
    d = {"text": text, "icon_custom_emoji_id": ICON[icon], "style": style}
    d.update(kw)
    return d


def main_menu(is_admin: bool = False) -> InlineKeyboardMarkup:
    """Main menu on /start: every action, coloured by meaning.
    Buy / bonus = green, everything else = blue."""
    b = InlineKeyboardBuilder()
    b.button(**_inline("Profile", "user", callback_data="menu:profile"))
    b.button(**_inline("Send Points", "coin", callback_data="menu:send"))
    b.button(**_inline("Daily Bonus", "trophy", "success",
                       callback_data="menu:bonus"))
    b.button(**_inline("Buy Points", "diamond", "success",
                       callback_data="menu:buy"))
    b.button(**_inline("Output Settings", "settings",
                       callback_data="menu:settings"))
    if is_admin:
        b.button(**_inline("Admin Panel", "crown", "success",
                           callback_data="menu:admin"))
        b.adjust(2, 2, 1, 1)
    else:
        b.adjust(2, 2, 1)
    return b.as_markup()


def admin_menu(pending: int = 0) -> InlineKeyboardMarkup:
    """Admin panel: everything works from buttons — no command
    typing needed. Broadcast / Add Point / Ban / Unban open a
    one-message flow; Stats / Payments act immediately."""
    b = InlineKeyboardBuilder()
    b.button(**_inline("Broadcast", "plane", callback_data="admin:broadcast"))
    b.button(**_inline("Add Point", "coin", "success",
                       callback_data="admin:addpoint"))
    b.button(**_inline("Ban User", "ban", "danger",
                       callback_data="admin:ban"))
    b.button(**_inline("Unban", "tick", "success",
                       callback_data="admin:unban"))
    b.button(**_inline("Stats", "chart", callback_data="admin:stats"))
    label = f"Payments ({pending})" if pending else "Payments"
    b.button(**_inline(label, "diamond", "success",
                       callback_data="admin:payments"))
    b.button(**_inline("Back to Menu", "back", "danger",
                       callback_data="menu:main"))
    b.adjust(2, 2, 2, 1)
    return b.as_markup()


def back_to_main_menu() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(**_inline("Back to Menu", "back", "danger",
                       callback_data="menu:main"))
    b.adjust(1)
    return b.as_markup()


def settings_menu(fmt: str, view: str) -> InlineKeyboardMarkup:
    """Format: Text / TXT / CSV. View: Show All / Fresh Only.
    The selected option is green with a tick; the rest are blue."""
    b = InlineKeyboardBuilder()
    for label, value, icon in (("Text", "text", "card"),
                               ("TXT File", "txt", "box"),
                               ("CSV File", "csv", "chart")):
        selected = fmt == value
        b.button(**_inline(label, "tick" if selected else icon,
                           "success" if selected else "primary",
                           callback_data=f"cfg:fmt:{value}"))
    for label, value in (("Show All", "all"), ("Fresh Only", "fresh")):
        selected = view == value
        b.button(**_inline(label, "tick" if selected else "sparkles",
                           "success" if selected else "primary",
                           callback_data=f"cfg:view:{value}"))
    b.button(**_inline("Back to Menu", "back", "danger",
                       callback_data="menu:main"))
    b.adjust(3, 2, 1)
    return b.as_markup()


def buy_methods_menu() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(**_inline("bKash", "coin", "success",
                       callback_data="buy:bkash"))
    b.button(**_inline("Nagad", "card", callback_data="buy:nagad"))
    b.button(**_inline("Cancel", "cross", "danger",
                       callback_data="menu:main"))
    b.adjust(2, 1)
    return b.as_markup()


def report_menu(has_fresh: bool) -> InlineKeyboardMarkup | None:
    """Under a report: download just the Fresh numbers as .txt."""
    if not has_fresh:
        return None
    b = InlineKeyboardBuilder()
    b.button(**_inline("Fresh Numbers (.txt)", "box", "success",
                       callback_data="dl:fresh"))
    b.adjust(1)
    return b.as_markup()


def payment_decide_menu(payment_id: int) -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(**_inline("Approve", "tick", "success",
                       callback_data=f"pay:approve:{payment_id}"))
    b.button(**_inline("Reject", "cross", "danger",
                       callback_data=f"pay:reject:{payment_id}"))
    b.adjust(2)
    return b.as_markup()


def cancel_fsm_menu() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    b.button(**_inline("Cancel", "cross", "danger",
                       callback_data="fsm:cancel"))
    b.adjust(1)
    return b.as_markup()
