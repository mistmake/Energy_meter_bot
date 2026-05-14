from aiogram.fsm.state import State, StatesGroup


class MeterForm(StatesGroup):
    waiting_spot_choice = State()
    waiting_confirmation = State()


class AddSpotForm(StatesGroup):
    waiting_spot_data = State()


class UndoForm(StatesGroup):
    waiting_confirmation = State()


class DeleteRecordForm(StatesGroup):
    waiting_spot_choice = State()
    waiting_record_choice = State()
    waiting_confirmation = State()


class RenameSpotForm(StatesGroup):
    waiting_spot_choice = State()
    waiting_new_name = State()


class DeleteSpotForm(StatesGroup):
    waiting_spot_choice = State()
    waiting_confirmation = State()
