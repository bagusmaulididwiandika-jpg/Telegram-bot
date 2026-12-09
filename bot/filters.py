from __future__ import annotations

from aiogram.enums import ChatType
from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message, TelegramObject

from bot.database import db
from bot.permissions import is_bot_admin, is_group_admin


class AdminFilter(BaseFilter):
    """Allow only configured bot administrators."""

    async def __call__(self, event: TelegramObject) -> bool:
        user = getattr(event, "from_user", None)
        return is_bot_admin(user.id if user else None)


class PrivateChatFilter(BaseFilter):
    async def __call__(self, event: TelegramObject) -> bool:
        if isinstance(event, Message):
            return event.chat.type == ChatType.PRIVATE
        if isinstance(event, CallbackQuery) and event.message:
            return event.message.chat.type == ChatType.PRIVATE
        return False


class GroupAdminFilter(BaseFilter):
    """Allow only Telegram group admins/creators or bot admins."""

    async def __call__(self, event: TelegramObject) -> bool:
        if isinstance(event, Message) and event.from_user:
            if event.chat.type not in {ChatType.GROUP, ChatType.SUPERGROUP}:
                return False
            return await is_group_admin(event.bot, event.chat.id, event.from_user.id)
        if isinstance(event, CallbackQuery) and event.from_user and event.message:
            if event.message.chat.type not in {ChatType.GROUP, ChatType.SUPERGROUP}:
                return False
            return await is_group_admin(event.bot, event.message.chat.id, event.from_user.id)
        return False


class FeatureEnabledFilter(BaseFilter):
    """Gate routers/handlers behind dynamic DB feature toggles."""

    def __init__(self, feature_key: str) -> None:
        self.feature_key = feature_key

    async def __call__(self, event: TelegramObject) -> bool:
        user = getattr(event, "from_user", None)
        if user and is_bot_admin(user.id):
            return True
        enabled = await db.settings.get_bool(self.feature_key, default=True)
        if not enabled:
            text = "This module is currently disabled by an administrator."
            if isinstance(event, Message):
                await event.answer(text)
            elif isinstance(event, CallbackQuery):
                await event.answer(text, show_alert=True)
            return False
        return True
