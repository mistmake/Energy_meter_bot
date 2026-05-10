import logging
import sqlite3
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, or_f
from aiogram.fsm.context import FSMContext
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from bot import db, sheets
from bot.config import settings
from bot.states import AddSpotForm

logger = logging.getLogger(__name__)

router = Router()

BTN_DATA = "Посмотреть данные"
BTN_ADD_SPOT = "Добавить счётчик"
BTN_SYNC = "Синхронизировать"
BTN_CANCEL = "Отменить"


def _main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_DATA), KeyboardButton(text=BTN_ADD_SPOT)],
            [KeyboardButton(text=BTN_SYNC), KeyboardButton(text=BTN_CANCEL)],
        ],
        resize_keyboard=True,
    )


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    user = message.from_user
    if user is not None:
        logger.info(f"/start from user_id={user.id} (username={user.username})")
        db.add_user(user.id, user.username)
    await state.clear()
    await message.answer(
        "Пришлите фото счетчика в чат, чтобы создать новую запись.",
        reply_markup=_main_keyboard(),
    )


@router.message(or_f(Command("data"), F.text == BTN_DATA))
async def cmd_data(message: Message) -> None:
    sheet_link = f'<a href="{sheets.get_sheet_url()}">Полная таблица</a>'
    records = db.get_last_records(10)
    if not records:
        await message.answer(f"{sheet_link}\n\nЗаписей пока нет.", disable_web_page_preview=True)
        return
    lines = [sheet_link, "", "<b>Последние 10 записей:</b>", ""]
    for r in records:
        date_str = r.date.strftime(settings.datetime_format)
        name = escape(r.spot_name)
        lines.append(f"• <b>{name}</b>: <code>{r.value:g}</code>\n   <i>{date_str}</i>")
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(or_f(Command("sync"), F.text == BTN_SYNC))
async def cmd_sync(message: Message) -> None:
    logger.info(f"/sync requested by user_id={message.from_user.id}")
    try:
        records = db.get_all_records_full()
        sheets.full_sync(records)
    except Exception as e:
        logger.error(f"Sheets full_sync failed: {e}", exc_info=True)
        await message.answer(f"Ошибка синхронизации: {escape(str(e))}")
        return
    logger.info(f"Sheets full_sync OK: {len(records)} records")
    await message.answer(f"Таблица синхронизирована ({len(records)} записей).")


@router.message(or_f(Command("cancel"), F.text == BTN_CANCEL))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("Нет активного действия.")
        return
    logger.warning(f"User {message.from_user.id} cancelled from state {current_state}")
    await state.clear()
    await message.answer("Действие отменено.")


@router.message(or_f(Command("add_spot"), F.text == BTN_ADD_SPOT))
async def cmd_add_spot(message: Message, state: FSMContext) -> None:
    await state.set_state(AddSpotForm.waiting_spot_data)
    await message.answer("Введите данные нового счетчика в формате: <code>имя номер</code>")


@router.message(AddSpotForm.waiting_spot_data)
async def add_spot_receive(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Неверный формат. Введите: имя номер")
        return
    parts = message.text.rsplit(maxsplit=1)
    if len(parts) != 2:
        await message.answer("Неверный формат. Введите: имя номер")
        return
    name, number_str = parts[0].strip(), parts[1]
    if not name:
        await message.answer("Имя не должно быть пустым. Попробуйте ещё раз.")
        return
    try:
        number = int(number_str)
    except ValueError:
        await message.answer("Номер должен быть целым числом. Попробуйте ещё раз.")
        return
    try:
        db.add_spot(name=name, number=number)
    except sqlite3.IntegrityError:
        await message.answer(f"Счётчик с номером {number} уже существует.")
        return
    logger.info(f"Spot added: {name} (#{number}) by user_id={message.from_user.id}")
    await state.clear()
    await message.answer(f"Счётчик добавлен: {name} (#{number})")
