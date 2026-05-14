import asyncio
import logging
import sqlite3
from datetime import datetime
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter, or_f
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from bot import db, sheets
from bot.config import PROJECT_ROOT, settings
from bot.keyboards import page_slice, paginated_keyboard
from bot.states import (
    AddSpotForm,
    DeleteRecordForm,
    DeleteSpotForm,
    RenameSpotForm,
    UndoForm,
)

logger = logging.getLogger(__name__)

router = Router()

BTN_DATA = "📊 Посмотреть данные"
BTN_ADD_SPOT = "➕ Добавить счётчик"
BTN_SYNC = "🔄 Синхронизировать"
BTN_UNDO = "↩️ Удалить последнюю"
BTN_DELETE = "🗑 Удалить запись"
BTN_RENAME_SPOT = "✏️ Переименовать счётчик"
BTN_DELETE_SPOT = "❌ Удалить счётчик"
BTN_CANCEL = "🚫 Отменить"


HELP_TEXT = (
    "<b>Как пользоваться ботом</b>\n"
    "\n"
    "📸 <b>Снять показание</b> — пришлите фото счётчика или введите число текстом, "
    "потом выберите счётчик из списка и подтвердите.\n"
    "\n"
    "Если бот ошибся при распознавании — нажмите <b>❌ Некорректно</b> и пришлите "
    "значение текстом (точка или запятая: <code>12345.6</code>).\n"
    "\n"
    "<b>Советы по фото:</b> снимайте прямо, без бликов, чтобы были видны все цифры — "
    "включая красные (доли кВт·ч) на механических счётчиках.\n"
    "\n"
    "<b>Кнопки меню:</b>\n"
    "📊 Данные — прирост по счётчикам + ссылка на таблицу\n"
    "➕ Добавить счётчик — перед первым замером\n"
    "🔄 Синхронизировать — вручную обновить Google-таблицу\n"
    "↩️ Удалить последнюю — откатить вашу последнюю запись\n"
    "🗑 Удалить запись — выбрать любую запись и стереть\n"
    "✏️ Переименовать / ❌ Удалить счётчик\n"
    "🚫 Отменить — прервать текущее действие"
)


def _main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_DATA), KeyboardButton(text=BTN_ADD_SPOT)],
            [KeyboardButton(text=BTN_SYNC), KeyboardButton(text=BTN_UNDO)],
            [KeyboardButton(text=BTN_DELETE), KeyboardButton(text=BTN_RENAME_SPOT)],
            [KeyboardButton(text=BTN_DELETE_SPOT), KeyboardButton(text=BTN_CANCEL)],
        ],
        resize_keyboard=True,
    )


def _undo_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[
            InlineKeyboardButton(text="🗑 Удалить", callback_data="undo:yes"),
            InlineKeyboardButton(text="🚫 Отмена", callback_data="undo:no"),
        ]]
    )


def _delete_spots_keyboard(spots: list[db.Spot], page: int) -> InlineKeyboardMarkup:
    return paginated_keyboard(
        items=spots,
        page=page,
        button_text=lambda i, s: s.name,
        button_callback=lambda s: f"delspot:{s.id}",
        page_callback=lambda p: f"delspotpage:{p}",
        cols=2,
    )


def _delete_records_keyboard(records: list[db.Record], page: int) -> InlineKeyboardMarkup:
    return paginated_keyboard(
        items=records,
        page=page,
        button_text=lambda i, r: str(i),
        button_callback=lambda r: f"delrec:{r.id}",
        page_callback=lambda p: f"delrecpage:{p}",
        cols=4,
    )


def _delete_confirm_keyboard(record_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"delconfirm:yes:{record_id}"),
        InlineKeyboardButton(text="🚫 Отмена", callback_data="delconfirm:no"),
    ]])


def _rename_spots_keyboard(spots: list[db.Spot], page: int) -> InlineKeyboardMarkup:
    return paginated_keyboard(
        items=spots,
        page=page,
        button_text=lambda i, s: s.name,
        button_callback=lambda s: f"renspot:{s.id}",
        page_callback=lambda p: f"renspotpage:{p}",
        cols=2,
    )


def _delete_spot_only_keyboard(spots: list[db.Spot], page: int) -> InlineKeyboardMarkup:
    return paginated_keyboard(
        items=spots,
        page=page,
        button_text=lambda i, s: s.name,
        button_callback=lambda s: f"dspot:{s.id}",
        page_callback=lambda p: f"dspotpage:{p}",
        cols=2,
    )


def _delete_spot_confirm_keyboard(spot_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Удалить", callback_data=f"dspotok:yes:{spot_id}"),
        InlineKeyboardButton(text="🚫 Отмена", callback_data="dspotok:no"),
    ]])


def _records_text(spot_name: str, page_records: list[db.Record]) -> str:
    lines = [f"Счётчик: <b>{escape(spot_name)}</b>", ""]
    for i, r in enumerate(page_records, start=1):
        date_str = datetime.fromisoformat(r.date).strftime(settings.datetime_format)
        lines.append(f"{i}. <code>{r.value:.10g}</code> — <i>{date_str}</i>")
    lines.append("")
    lines.append("Выберите номер записи для удаления.")
    return "\n".join(lines)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    user = message.from_user
    if user is not None:
        logger.info(f"/start from user_id={user.id} (username={user.username})")
        db.add_user(user.id, user.username)
    await state.clear()
    await message.answer(
        "📸 Пришлите фото счётчика в чат, чтобы создать новую запись.\n\n"
        "Подробная инструкция — /help.",
        reply_markup=_main_keyboard(),
    )


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(HELP_TEXT, reply_markup=_main_keyboard())


@router.message(or_f(Command("data"), F.text == BTN_DATA))
async def cmd_data(message: Message, state: FSMContext) -> None:
    await state.clear()
    sheet_link = f'<a href="{sheets.get_sheet_url()}">Полная таблица</a>'
    summary = db.get_spots_summary()
    if not summary.spots:
        await message.answer(f"{sheet_link}\n\nℹ️ Счётчиков пока нет.", disable_web_page_preview=True)
        return
    lines = [sheet_link, "", "📊 <b>Расход с прошлого замера:</b>", ""]
    for s in summary.spots:
        name = escape(s.name)
        if s.curr_value is None:
            lines.append(f"<b>{name}</b> — <i>нет данных</i>")
            continue
        date_str = datetime.fromisoformat(s.curr_date).strftime(settings.datetime_format)
        if s.diff is None:
            lines.append(f"<b>{name}</b> — <code>{s.curr_value:.10g}</code> <i>(первый замер)</i>")
        else:
            lines.append(f"<b>{name}</b> — <code>{s.diff:.10g}</code>")
        lines.append(f"<i>{date_str}</i>")
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(or_f(Command("sync"), F.text == BTN_SYNC))
async def cmd_sync(message: Message, state: FSMContext) -> None:
    await state.clear()
    logger.info(f"/sync requested by user_id={message.from_user.id}")
    try:
        summary = db.get_spots_summary()
        await asyncio.to_thread(sheets.full_sync, summary)
    except Exception as e:
        logger.error(f"Sheets full_sync failed: {e}", exc_info=True)
        await message.answer(f"⚠️ Ошибка синхронизации: {escape(str(e))}")
        return
    logger.info(f"Sheets full_sync OK: {len(summary.spots)} spots")
    await message.answer(f"✅ Таблица синхронизирована ({len(summary.spots)} счётчиков).")


@router.message(or_f(Command("cancel"), F.text == BTN_CANCEL))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    current_state = await state.get_state()
    if current_state is None:
        await message.answer("ℹ️ Нет активного действия.")
        return
    logger.warning(f"User {message.from_user.id} cancelled from state {current_state}")
    await state.clear()
    await message.answer("🚫 Действие отменено.")


@router.message(or_f(Command("add_spot"), F.text == BTN_ADD_SPOT))
async def cmd_add_spot(message: Message, state: FSMContext) -> None:
    await state.set_state(AddSpotForm.waiting_spot_data)
    await message.answer("Введите имя нового счётчика.")


@router.message(or_f(Command("undo"), F.text == BTN_UNDO))
async def cmd_undo(message: Message, state: FSMContext) -> None:
    user_id = message.from_user.id
    record = db.get_last_record_by_user(user_id)
    if record is None:
        await message.answer("ℹ️ У вас нет записей для удаления.")
        return
    await state.set_state(UndoForm.waiting_confirmation)
    await state.update_data(record_id=record.id, photo=record.photo)
    date_str = datetime.fromisoformat(record.date).strftime(settings.datetime_format)
    text = (
        "🗑 Удалить последнюю запись?\n\n"
        f"<b>{escape(record.spot_name)}</b> — <code>{record.value:.10g}</code> кВт·ч\n"
        f"<i>{date_str}</i>"
    )
    await message.answer(text, reply_markup=_undo_keyboard())


@router.message(or_f(Command("delete_record"), F.text == BTN_DELETE))
async def cmd_delete_record(message: Message, state: FSMContext) -> None:
    spots = db.get_spots()
    if not spots:
        await state.clear()
        await message.answer("ℹ️ Счётчиков пока нет.")
        return
    await state.set_state(DeleteRecordForm.waiting_spot_choice)
    await message.answer(
        "Выберите счётчик для удаления записи:",
        reply_markup=_delete_spots_keyboard(spots, page=0),
    )


@router.message(or_f(Command("rename_spot"), F.text == BTN_RENAME_SPOT))
async def cmd_rename_spot(message: Message, state: FSMContext) -> None:
    spots = db.get_spots()
    if not spots:
        await state.clear()
        await message.answer("ℹ️ Счётчиков пока нет.")
        return
    await state.set_state(RenameSpotForm.waiting_spot_choice)
    await message.answer(
        "Выберите счётчик для переименования:",
        reply_markup=_rename_spots_keyboard(spots, page=0),
    )


@router.message(or_f(Command("delete_spot"), F.text == BTN_DELETE_SPOT))
async def cmd_delete_spot(message: Message, state: FSMContext) -> None:
    spots = db.get_spots()
    if not spots:
        await state.clear()
        await message.answer("ℹ️ Счётчиков пока нет.")
        return
    await state.set_state(DeleteSpotForm.waiting_spot_choice)
    await message.answer(
        "Выберите счётчик для удаления:",
        reply_markup=_delete_spot_only_keyboard(spots, page=0),
    )


@router.message(AddSpotForm.waiting_spot_data)
async def add_spot_receive(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not name:
        await message.answer("⚠️ Имя не должно быть пустым. Попробуйте ещё раз.")
        return
    try:
        spot_id = db.add_spot(name=name)
    except sqlite3.IntegrityError:
        await message.answer(f"⚠️ Счётчик с именем «{name}» уже существует.")
        return
    logger.info(f"Spot added: {name} (id={spot_id}) by user_id={message.from_user.id}")
    await state.clear()
    await message.answer(f"✅ Счётчик добавлен: {name}")


@router.callback_query(F.data == "undo:yes", UndoForm.waiting_confirmation)
async def on_undo_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    record_id = data["record_id"]
    photo = data.get("photo")
    try:
        db.delete_record(record_id)
    except Exception as e:
        logger.error(f"DB delete_record failed: {e}", exc_info=True)
        await state.clear()
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("⚠️ Ошибка удаления записи.")
        await callback.answer()
        return

    if photo:
        try:
            (PROJECT_ROOT / photo).unlink(missing_ok=True)
        except OSError as e:
            logger.warning(f"Could not delete photo file {photo}: {e}")

    logger.info(f"User {callback.from_user.id} deleted record id={record_id}")
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("🗑 Запись удалена.")
    await callback.answer()


@router.callback_query(F.data == "undo:no", UndoForm.waiting_confirmation)
async def on_undo_reject(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("🚫 Удаление отменено.")
    await callback.answer()


@router.message(UndoForm.waiting_confirmation)
async def on_message_in_undo_confirmation(message: Message) -> None:
    await message.answer("Подтвердите кнопкой выше или /cancel для отмены.")


@router.callback_query(F.data.startswith("delspotpage:"), DeleteRecordForm.waiting_spot_choice)
async def on_delete_spot_page(callback: CallbackQuery) -> None:
    page = int(callback.data.split(":", 1)[1])
    spots = db.get_spots()
    await callback.message.edit_reply_markup(reply_markup=_delete_spots_keyboard(spots, page))
    await callback.answer()


@router.callback_query(F.data.startswith("delspot:"), DeleteRecordForm.waiting_spot_choice)
async def on_delete_spot_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    spot_id = int(callback.data.split(":", 1)[1])
    records = db.get_records_for_spot(spot_id)
    if not records:
        await state.clear()
        await callback.message.edit_text("ℹ️ У этого счётчика нет записей.")
        await callback.answer()
        return
    await state.update_data(spot_id=spot_id)
    await state.set_state(DeleteRecordForm.waiting_record_choice)
    page = 0
    page_records = page_slice(records, page)
    await callback.message.edit_text(
        _records_text(records[0].spot_name, page_records),
        reply_markup=_delete_records_keyboard(records, page),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("delrecpage:"), DeleteRecordForm.waiting_record_choice)
async def on_delete_record_page(callback: CallbackQuery, state: FSMContext) -> None:
    page = int(callback.data.split(":", 1)[1])
    data = await state.get_data()
    spot_id = data["spot_id"]
    records = db.get_records_for_spot(spot_id)
    if not records:
        await state.clear()
        await callback.message.edit_text("ℹ️ У этого счётчика больше нет записей.")
        await callback.answer()
        return
    page_records = page_slice(records, page)
    await callback.message.edit_text(
        _records_text(records[0].spot_name, page_records),
        reply_markup=_delete_records_keyboard(records, page),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("delrec:"), DeleteRecordForm.waiting_record_choice)
async def on_delete_record_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    record_id = int(callback.data.split(":", 1)[1])
    record = db.get_record_by_id(record_id)
    if record is None:
        await state.clear()
        await callback.message.edit_text("ℹ️ Запись уже удалена.")
        await callback.answer()
        return
    await state.set_state(DeleteRecordForm.waiting_confirmation)
    date_str = datetime.fromisoformat(record.date).strftime(settings.datetime_format)
    text = (
        "🗑 Удалить запись?\n\n"
        f"<b>{escape(record.spot_name)}</b> — <code>{record.value:.10g}</code> кВт·ч\n"
        f"<i>{date_str}</i>"
    )
    await callback.message.edit_text(text, reply_markup=_delete_confirm_keyboard(record.id))
    await callback.answer()


@router.callback_query(F.data.startswith("delconfirm:yes:"), DeleteRecordForm.waiting_confirmation)
async def on_delete_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    record_id = int(callback.data.split(":", 2)[2])
    try:
        photo = db.delete_record(record_id)
    except Exception as e:
        logger.error(f"DB delete_record failed: {e}", exc_info=True)
        await state.clear()
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("⚠️ Ошибка удаления записи.")
        await callback.answer()
        return

    if photo:
        try:
            (PROJECT_ROOT / photo).unlink(missing_ok=True)
        except OSError as e:
            logger.warning(f"Could not delete photo file {photo}: {e}")

    logger.info(f"User {callback.from_user.id} deleted record id={record_id} via /delete_record")
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("🗑 Запись удалена.")
    await callback.answer()


@router.callback_query(F.data == "delconfirm:no", DeleteRecordForm.waiting_confirmation)
async def on_delete_reject(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("🚫 Удаление отменено.")
    await callback.answer()


@router.message(StateFilter(
    DeleteRecordForm.waiting_spot_choice,
    DeleteRecordForm.waiting_record_choice,
    DeleteRecordForm.waiting_confirmation,
    DeleteSpotForm.waiting_spot_choice,
    DeleteSpotForm.waiting_confirmation,
    RenameSpotForm.waiting_spot_choice,
))
async def on_message_in_delete_flow(message: Message) -> None:
    await message.answer("Выберите кнопкой выше или /cancel для отмены.")


@router.callback_query(F.data.startswith("renspotpage:"), RenameSpotForm.waiting_spot_choice)
async def on_rename_spot_page(callback: CallbackQuery) -> None:
    page = int(callback.data.split(":", 1)[1])
    spots = db.get_spots()
    await callback.message.edit_reply_markup(reply_markup=_rename_spots_keyboard(spots, page))
    await callback.answer()


@router.callback_query(F.data.startswith("renspot:"), RenameSpotForm.waiting_spot_choice)
async def on_rename_spot_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    spot_id = int(callback.data.split(":", 1)[1])
    spot = next((s for s in db.get_spots() if s.id == spot_id), None)
    if spot is None:
        await state.clear()
        await callback.message.edit_text("⚠️ Счётчик не найден.")
        await callback.answer()
        return
    await state.update_data(spot_id=spot_id, old_name=spot.name)
    await state.set_state(RenameSpotForm.waiting_new_name)
    await callback.message.edit_text(
        f"Введите новое имя для <b>{escape(spot.name)}</b>:",
        reply_markup=None,
    )
    await callback.answer()


@router.message(RenameSpotForm.waiting_new_name)
async def on_rename_spot_receive(message: Message, state: FSMContext) -> None:
    new_name = (message.text or "").strip()
    if not new_name:
        await message.answer("⚠️ Имя не должно быть пустым. Попробуйте ещё раз.")
        return
    data = await state.get_data()
    spot_id = data["spot_id"]
    old_name = data["old_name"]
    if new_name == old_name:
        await state.clear()
        await message.answer("ℹ️ Имя не изменилось.")
        return
    try:
        db.rename_spot(spot_id, new_name)
    except sqlite3.IntegrityError:
        await message.answer(f"⚠️ Счётчик с именем «{new_name}» уже существует. Попробуйте ещё раз.")
        return
    logger.info(
        f"Spot renamed: id={spot_id}, {old_name!r} -> {new_name!r} "
        f"by user_id={message.from_user.id}"
    )
    await state.clear()
    await message.answer(f"✏️ Переименовано: <b>{escape(old_name)}</b> → <b>{escape(new_name)}</b>")


@router.callback_query(F.data.startswith("dspotpage:"), DeleteSpotForm.waiting_spot_choice)
async def on_delete_spot_only_page(callback: CallbackQuery) -> None:
    page = int(callback.data.split(":", 1)[1])
    spots = db.get_spots()
    await callback.message.edit_reply_markup(reply_markup=_delete_spot_only_keyboard(spots, page))
    await callback.answer()


@router.callback_query(F.data.startswith("dspot:"), DeleteSpotForm.waiting_spot_choice)
async def on_delete_spot_only_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    spot_id = int(callback.data.split(":", 1)[1])
    spot = next((s for s in db.get_spots() if s.id == spot_id), None)
    if spot is None:
        await state.clear()
        await callback.message.edit_text("⚠️ Счётчик не найден.")
        await callback.answer()
        return
    total, with_photo = db.count_records_for_spot(spot_id)
    await state.set_state(DeleteSpotForm.waiting_confirmation)
    await state.update_data(spot_id=spot_id, spot_name=spot.name)
    lines = [
        f"❌ Удалить счётчик <b>{escape(spot.name)}</b>?",
    ]
    if total > 0:
        lines.append("")
        lines.append(f"⚠ Будут также удалены <b>{total}</b> записей и <b>{with_photo}</b> фото.")
    await callback.message.edit_text(
        "\n".join(lines),
        reply_markup=_delete_spot_confirm_keyboard(spot_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("dspotok:yes:"), DeleteSpotForm.waiting_confirmation)
async def on_delete_spot_only_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    spot_id = int(callback.data.split(":", 2)[2])
    data = await state.get_data()
    spot_name = data.get("spot_name", "?")
    try:
        photos = db.delete_spot(spot_id)
    except Exception as e:
        logger.error(f"DB delete_spot failed: {e}", exc_info=True)
        await state.clear()
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer("⚠️ Ошибка удаления счётчика.")
        await callback.answer()
        return

    removed = 0
    for photo in photos:
        try:
            (PROJECT_ROOT / photo).unlink(missing_ok=True)
            removed += 1
        except OSError as e:
            logger.warning(f"Could not delete photo file {photo}: {e}")

    logger.info(
        f"User {callback.from_user.id} deleted spot id={spot_id} ({spot_name!r}), "
        f"removed {len(photos)} records and {removed} photo files"
    )
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(f"🗑 Счётчик <b>{escape(spot_name)}</b> удалён.")
    await callback.answer()


@router.callback_query(F.data == "dspotok:no", DeleteSpotForm.waiting_confirmation)
async def on_delete_spot_only_reject(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("🚫 Удаление отменено.")
    await callback.answer()
