import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

logger = logging.getLogger(__name__)


class WhitelistMiddleware(BaseMiddleware):
    def __init__(self, allowed_ids: frozenset[int]) -> None:
        self.allowed_ids = allowed_ids

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        if user is None or user.id in self.allowed_ids:
            return await handler(event, data)
        logger.warning(f"Access denied: user_id={user.id} (username={user.username})")
        if isinstance(event, Message):
            await event.answer("🔒 У вас нет доступа к этому боту.")
        elif isinstance(event, CallbackQuery):
            await event.answer("🔒 Нет доступа", show_alert=True)
        return None
