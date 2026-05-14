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

from bot import db
from bot.config import PROJECT_ROOT, settings
from bot.keyboards import paginated_keyboard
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

MAX_METER_VALUE = 10_000_000


def _is_valid_value(value: float) -> bool:
    return 0 < value < MAX_METER_VALUE


def _confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="✅ Корректно", callback_data="confirm:yes"),
            InlineKeyboardButton(text="❌ Некорректно", callback_data="confirm:no"),
        ]]
    )


def _spots_keyboard(spots: list[db.Spot], page: int) -> InlineKeyboardMarkup:
    return paginated_keyboard(
        items=spots,
        page=page,
        button_text=lambda i, s: s.name,
        button_callback=lambda s: f"spot:{s.id}",
        page_callback=lambda p: f"page:{p}",
        cols=2,
    )


async def _start_spot_choice(
    message: Message, state: FSMContext, value: float, photo_path: str | None
) -> None:
    spots = db.get_spots()
    if not spots:
        await message.answer("ℹ️ Список счётчиков пуст. Добавьте счётчик через /add_spot.")
        return
    await state.update_data(value=value, photo_path=photo_path, page=0)
    await state.set_state(MeterForm.waiting_spot_choice)
    await message.answer("Выберите счётчик:", reply_markup=_spots_keyboard(spots, page=0))


@router.message(F.photo, StateFilter(None))
async def on_photo(message: Message, state: FSMContext, bot: Bot) -> None:
    file_id = message.photo[-1].file_id
    path = await save_photo(bot, file_id)
    logger.info(f"Photo received from user_id={message.from_user.id}, saved to {path.name}")
    value = await extract_data_from_photo(path)
    if value is None or not _is_valid_value(value):
        logger.warning(f"Photo {path.name} extraction failed or out of range (value={value}), asking retry")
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
    if not _is_valid_value(value):
        logger.warning(f"Value out of range from user_id={message.from_user.id}: {value}")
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


@router.callback_query(F.data.startswith("page:"), MeterForm.waiting_spot_choice)
async def on_page_change(callback: CallbackQuery, state: FSMContext) -> None:
    page = int(callback.data.split(":", 1)[1])
    await state.update_data(page=page)
    spots = db.get_spots()
    await callback.message.edit_reply_markup(reply_markup=_spots_keyboard(spots, page))
    await callback.answer()


@router.message(MeterForm.waiting_confirmation)
async def on_message_in_confirmation(message: Message) -> None:
    await message.answer("Подтвердите ввод кнопкой выше или /cancel для отмены.")


@router.callback_query(F.data.startswith("spot:"), MeterForm.waiting_spot_choice)
async def on_spot_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    spot_id = int(callback.data.split(":", 1)[1])
    spot = next((s for s in db.get_spots() if s.id == spot_id), None)
    if spot is None:
        logger.error(f"Spot id={spot_id} not found (selected by user {callback.from_user.id})")
        await callback.answer("⚠️ Счётчик не найден", show_alert=True)
        return

    data = await state.get_data()
    value = data["value"]

    logger.info(f"User {callback.from_user.id} selected spot_id={spot_id}")
    date = datetime.now().replace(microsecond=0)
    await state.update_data(spot_id=spot_id, date=date.isoformat(timespec="seconds"))
    await state.set_state(MeterForm.waiting_confirmation)

    prev = db.get_last_record_for_spot(spot_id)
    date_str = date.strftime(settings.datetime_format)
    lines = [
        "🔍 Проверьте ввод",
        "",
        f"Счётчик: <b>{escape(spot.name)}</b>",
        f"Значение: <code>{value:.10g}</code> кВт·ч",
        f"Дата: <i>{date_str}</i>",
    ]
    if prev is not None:
        prev_date = datetime.fromisoformat(prev.date).strftime(settings.datetime_format)
        diff = value - prev.value
        diff_str = f"+{diff:.10g}" if diff >= 0 else f"{diff:.10g}"
        lines.append("")
        lines.append(f"Предыдущее: <code>{prev.value:.10g}</code> от <i>{prev_date}</i>")
        lines.append(f"Прирост: <code>{diff_str}</code>")
        if diff < 0:
            logger.warning(
                f"User {callback.from_user.id} entered value={value} for spot_id={spot_id} "
                f"that is less than previous={prev.value} (diff={diff})"
            )
            lines.append("")
            lines.append(f"⚠ Меньше предыдущего на <code>{-diff:.10g}</code>. Проверьте ввод.")
    await callback.message.edit_text("\n".join(lines), reply_markup=_confirm_keyboard())
    await callback.answer()


@router.callback_query(F.data == "confirm:yes", MeterForm.waiting_confirmation)
async def on_confirm_yes(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    user = callback.from_user
    db.add_user(user.id, user.username)
    date_iso = data.get("date")
    date = datetime.fromisoformat(date_iso) if date_iso else None
    try:
        _, date = db.add_record(
            spot_id=data["spot_id"],
            value=data["value"],
            user_id=user.id,
            photo_path=data.get("photo_path"),
            date=date,
        )
    except Exception as e:
        logger.error(f"DB add_record failed: {e}", exc_info=True)
        await state.clear()
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("⚠️ Ошибка записи в БД. Попробуйте ещё раз.")
        await callback.answer()
        return

    logger.info(
        f"Record saved: spot_id={data['spot_id']}, value={data['value']}, "
        f"date={date.isoformat()}, user={user.id}"
    )

    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("✅ Запись успешно сохранена.")
    await callback.answer()


@router.callback_query(F.data == "confirm:no", MeterForm.waiting_confirmation)
async def on_confirm_no(callback: CallbackQuery, state: FSMContext) -> None:
    logger.warning(f"User {callback.from_user.id} rejected verification, asking retry")
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(_RETRY_TEXT)
    await callback.answer()


@router.callback_query()
async def on_stale_callback(callback: CallbackQuery) -> None:
    logger.warning(
        f"Stale callback from user_id={callback.from_user.id}: data={callback.data!r}"
    )
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await callback.answer("⏳ Кнопка устарела", show_alert=False)
