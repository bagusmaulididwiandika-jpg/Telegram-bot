from __future__ import annotations

import time

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage

from config import settings

START_TIME = time.time()


def get_uptime_seconds() -> float:
    return max(0.0, time.time() - START_TIME)


def create_bot() -> Bot:
    if not settings.bot_token.strip():
        raise RuntimeError(
            "BOT_TOKEN is not configured. Set BOT_TOKEN in your .env file before running main.py."
        )
    return Bot(
        token=settings.bot_token.strip(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


storage = MemoryStorage()
dp = Dispatcher(storage=storage)
bot: Bot | None = create_bot() if settings.bot_token.strip() else None
