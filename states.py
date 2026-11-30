"""FSM states for the checker bot."""
from aiogram.fsm.state import State, StatesGroup


class SendPointsStates(StatesGroup):
    waiting_input = State()   # one message: "<user_id> <amount>"


class BuyPointsStates(StatesGroup):
    waiting_amount = State()  # amount in Taka
    waiting_trxid = State()   # payment TrxID


class BroadcastStates(StatesGroup):
    waiting_text = State()    # the announcement text


class AdminStates(StatesGroup):
    waiting_addpoint_input = State()  # "<user_id> <amount>"
    waiting_ban_input = State()       # "<user_id> [reason]"
    waiting_unban_input = State()     # "<user_id>"
