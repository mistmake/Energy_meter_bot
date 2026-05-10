import logging
from datetime import datetime
from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot import db, sheets
from bot.config import PROJECT_ROOT, settings
from bot.photo import extract_data_from_photo, save_photo
from bot.states import MeterForm

logger = logging.getLogger(__name__)

router = Router()


_RETRY_TEXT = (
    "Значение не определено или не корректно.\n"
    "Попробуйте ввести значение ещё раз одним из способов:\n"
    "1. Фото счётчика\n"
    "2. Значение счётчика."
)


def _confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="Корректно", callback_data="confirm:yes"),
            InlineKeyboardButton(text="Некорректно", callback_data="confirm:no"),
        ]]
    )


def _spots_keyboard(spots: list[db.Spot]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"{s.name} (#{s.number})", callback_data=f"spot:{s.number}")]
            for s in spots
        ]
    )


async def _start_spot_choice(
    message: Message, state: FSMContext, value: float, photo_path: str | None
) -> None:
    spots = db.get_spots()
    if not spots:
        await message.answer("Список счётчиков пуст. Добавьте счётчик через /add_spot.")
        return
    await state.update_data(value=value, photo_path=photo_path)
    await state.set_state(MeterForm.waiting_spot_choice)
    await message.answer("Выберите счётчик:", reply_markup=_spots_keyboard(spots))


@router.message(F.photo, StateFilter(None))
async def on_photo(message: Message, state: FSMContext, bot: Bot) -> None:
    file_id = message.photo[-1].file_id
    path = await save_photo(bot, file_id)
    logger.info(f"Photo received from user_id={message.from_user.id}, saved to {path.name}")
    value = await extract_data_from_photo(path)
    if value is None or value <= 0:
        logger.warning(f"Photo {path.name} extraction failed, asking retry")
        await message.answer(_RETRY_TEXT)
        return
    photo_rel = str(path.relative_to(PROJECT_ROOT))
    await _start_spot_choice(message, state, value, photo_rel)


@router.message(F.text, StateFilter(None))
async def on_text_value(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if not text or "\n" in text or text.startswith("/"):
        logger.warning(f"Invalid text input from user_id={message.from_user.id}")
        await message.answer(_RETRY_TEXT)
        return
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        logger.warning(f"Non-numeric text from user_id={message.from_user.id}: {text!r}")
        await message.answer(_RETRY_TEXT)
        return
    if value <= 0:
        logger.warning(f"Non-positive value from user_id={message.from_user.id}: {value}")
        await message.answer(_RETRY_TEXT)
        return
    logger.info(f"Text value received from user_id={message.from_user.id}: {value}")
    await _start_spot_choice(message, state, value, photo_path=None)


@router.message(StateFilter(None))
async def on_other_in_idle(message: Message) -> None:
    logger.warning(f"Unsupported input from user_id={message.from_user.id}")
    await message.answer(_RETRY_TEXT)


@router.message(MeterForm.waiting_spot_choice)
async def on_message_in_spot_choice(message: Message) -> None:
    await message.answer("Выберите счётчик из меню выше или /cancel для отмены.")


@router.message(MeterForm.waiting_confirmation)
async def on_message_in_confirmation(message: Message) -> None:
    await message.answer("Подтвердите ввод кнопкой выше или /cancel для отмены.")


@router.callback_query(F.data.startswith("spot:"), MeterForm.waiting_spot_choice)
async def on_spot_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    spot_num = int(callback.data.split(":", 1)[1])
    spot = next((s for s in db.get_spots() if s.number == spot_num), None)
    if spot is None:
        logger.error(f"Spot #{spot_num} not found (selected by user {callback.from_user.id})")
        await callback.answer("Счётчик не найден", show_alert=True)
        return

    data = await state.get_data()
    value = data["value"]

    logger.info(f"User {callback.from_user.id} selected spot_num={spot_num}")
    await state.update_data(spot_num=spot_num, spot_name=spot.name)
    await state.set_state(MeterForm.waiting_confirmation)

    date_str = datetime.now().strftime(settings.datetime_format)
    text = (
        "Проверьте ввод\n\n"
        f"Счётчик: <b>{escape(spot.name)}</b>, #{spot_num}\n"
        f"Значение: <code>{value:g}</code> Кв.\n"
        f"Дата: <i>{date_str}</i>"
    )
    await callback.message.edit_text(text, reply_markup=_confirm_keyboard())
    await callback.answer()


@router.callback_query(F.data == "confirm:yes", MeterForm.waiting_confirmation)
async def on_confirm_yes(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    user = callback.from_user
    db.add_user(user.id, user.username)
    try:
        _, date = db.add_record(
            spot_num=data["spot_num"],
            value=data["value"],
            user_id=user.id,
            photo_path=data.get("photo_path"),
        )
    except Exception as e:
        logger.error(f"DB add_record failed: {e}", exc_info=True)
        await state.clear()
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("Ошибка записи в БД. Попробуйте ещё раз.")
        await callback.answer()
        return

    logger.info(
        f"Record saved: spot={data['spot_num']}, value={data['value']}, "
        f"date={date.isoformat()}, user={user.id}"
    )

    sheets_warning = ""
    try:
        sheets.append_row(
            date=date,
            spot_name=data["spot_name"],
            value=data["value"],
            username=user.username,
        )
    except Exception as e:
        logger.warning(f"Sheets append failed: {e}")
        sheets_warning = "\n\nНе удалось обновить Google Sheets — попробуйте /sync позже."

    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("Запись успешно сохранена." + sheets_warning)
    await callback.answer()


@router.callback_query(F.data == "confirm:no", MeterForm.waiting_confirmation)
async def on_confirm_no(callback: CallbackQuery, state: FSMContext) -> None:
    logger.warning(f"User {callback.from_user.id} rejected verification, asking retry")
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(_RETRY_TEXT)
    await callback.answer()
