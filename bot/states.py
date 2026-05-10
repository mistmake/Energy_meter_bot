from aiogram.fsm.state import State, StatesGroup


class MeterForm(StatesGroup):
    waiting_spot_choice = State()
    waiting_confirmation = State()


class AddSpotForm(StatesGroup):
    waiting_spot_data = State()
