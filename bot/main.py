import asyncio
import logging
from logging.handlers import RotatingFileHandler

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from bot import db
from bot.config import settings
from bot.handlers import commands, meter
from bot.middlewares import WhitelistMiddleware


def _setup_logging() -> None:
    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")

    stream = logging.StreamHandler()
    stream.setFormatter(fmt)

    file = RotatingFileHandler(
        settings.log_path,
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()
    root.addHandler(stream)
    root.addHandler(file)


async def main() -> None:
    _setup_logging()
    logging.getLogger(__name__).info("Bot starting")
    db.init_db()

    bot = Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    whitelist = WhitelistMiddleware(settings.whitelist_user_ids)
    dp.message.middleware(whitelist)
    dp.callback_query.middleware(whitelist)

    dp.include_router(commands.router)
    dp.include_router(meter.router)

    await bot.delete_webhook(drop_pending_updates=True)
    await bot.set_my_commands([
        BotCommand(command="start", description="🚀 Запуск бота"),
        BotCommand(command="help", description="❓ Как пользоваться"),
        BotCommand(command="data", description="📊 Посмотреть данные"),
        BotCommand(command="add_spot", description="➕ Добавить счётчик"),
        BotCommand(command="sync", description="🔄 Синхронизировать с Google Sheets"),
        BotCommand(command="undo", description="↩️ Удалить последнюю запись"),
        BotCommand(command="delete_record", description="🗑 Удалить запись"),
        BotCommand(command="rename_spot", description="✏️ Переименовать счётчик"),
        BotCommand(command="delete_spot", description="❌ Удалить счётчик"),
        BotCommand(command="cancel", description="🚫 Отменить действие"),
    ])
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

