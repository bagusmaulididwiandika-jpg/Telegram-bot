from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject, User as TgUser

from bot.database import db
from bot.logger import logger
from bot.permissions import is_bot_admin
from config import settings


class UserContextMiddleware(BaseMiddleware):
    """Registers/updates users, enforces bans, maintenance mode, and rate limits."""

    def __init__(self) -> None:
        self._last_seen: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user: TgUser | None = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        admin_flag = is_bot_admin(tg_user.id)

        # Rate limiting for non-admins
        if not admin_flag and settings.rate_limit_seconds > 0:
            now = time.monotonic()
            prev = self._last_seen.get(tg_user.id, 0.0)
            if now - prev < settings.rate_limit_seconds:
                if isinstance(event, CallbackQuery):
                    await event.answer("Slow down slightly and try again.", show_alert=False)
                return None
            self._last_seen[tg_user.id] = now

        # Upsert user record
        try:
            db_user = await db.users.upsert_user(
                user_id=tg_user.id,
                username=tg_user.username,
                first_name=tg_user.first_name,
                last_name=tg_user.last_name,
                language_code=tg_user.language_code or settings.default_language,
                is_admin=admin_flag,
                default_timezone=settings.default_timezone,
                allow_registration=settings.allow_registration,
            )
        except Exception as exc:
            logger.error("User upsert failed for %s: %s", tg_user.id, exc)
            db_user = None

        if db_user is None and not admin_flag:
            if isinstance(event, Message):
                await event.answer("New user registration is currently paused.")
            return None

        if db_user and db_user.is_banned and not admin_flag:
            reason = db_user.ban_reason or "Policy violation"
            if isinstance(event, Message):
                await event.answer(f"Your access to this bot is restricted.\nReason: {reason}")
            elif isinstance(event, CallbackQuery):
                await event.answer("Access restricted.", show_alert=True)
            return None

        # Maintenance mode check
        if not admin_flag:
            maintenance = await db.settings.get_bool("maintenance_mode", default=False)
            if maintenance:
                notice = "The bot is currently undergoing maintenance. Please check back shortly."
                if isinstance(event, Message):
                    await event.answer(notice)
                elif isinstance(event, CallbackQuery):
                    await event.answer(notice, show_alert=True)
                return None

        # Increment command counter
        if isinstance(event, Message) and event.text and event.text.startswith("/"):
            try:
                await db.users.increment_commands(tg_user.id)
            except Exception as exc:
                logger.debug("Command increment error: %s", exc)

        data["db_user"] = db_user
        data["is_admin"] = admin_flag
        return await handler(event, data)
