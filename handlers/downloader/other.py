from __future__ import annotations

from aiogram import Router
from aiogram.types import Message

from handlers.downloader.common import execute_and_send_media, present_url_options
from services.downloader_service import detect_platform_key

SUPPORTS_COOKIES = True

router = Router(name="downloader_other")


async def handle_inspect(
    message: Message, user_id: int, url: str, platform_key: str | None = None
) -> None:
    key = platform_key or detect_platform_key(url)
    await present_url_options(
        message,
        user_id,
        url,
        platform_key=key,
        supports_cookies=SUPPORTS_COOKIES,
    )


async def handle_download(
    target_msg: Message,
    user_id: int,
    url: str,
    mode: str,
    quality: str,
    platform_key: str | None = None,
) -> None:
    key = platform_key or detect_platform_key(url)
    await execute_and_send_media(
        target_msg,
        user_id,
        url,
        mode=mode,
        quality=quality,
        platform_key=key,
    )
