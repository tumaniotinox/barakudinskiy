"""FSM-состояния управляющего бота."""

from aiogram.fsm.state import State, StatesGroup


class BotStates(StatesGroup):
    waiting_source_to_add = State()
    waiting_target_channel = State()
    waiting_publish_interval = State()
    waiting_check_interval = State()
    waiting_min_length = State()
    waiting_max_length = State()
    waiting_initial_count = State()
    waiting_footer = State()
