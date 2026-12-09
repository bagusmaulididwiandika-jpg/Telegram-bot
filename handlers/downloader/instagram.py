from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.utils import extract_command_args, extract_first_url
from handlers.downloader.common import execute_and_send_media, present_url_options

PLATFORM_KEY = "instagram"
PLATFORM_LABEL = "Instagram"
# Instagram intentionally works without cookies
SUPPORTS_COOKIES = False

router = Router(name="downloader_instagram")


async def handle_inspect(message: Message, user_id: int, url: str) -> None:
    await present_url_options(
        message,
        user_id,
        url,
        platform_key=PLATFORM_KEY,
        supports_cookies=SUPPORTS_COOKIES,
    )


async def handle_download(
    target_msg: Message, user_id: int, url: str, mode: str, quality: str
) -> None:
    await execute_and_send_media(
        target_msg,
        user_id,
        url,
        mode=mode,
        quality=quality,
        platform_key=PLATFORM_KEY,
    )


@router.message(Command("ig", "instagram"))
async def cmd_instagram(message: Message) -> None:
    if not message.from_user:
        return
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer(
            "Usage: <code>/ig &lt;instagram_url&gt;</code>\n"
            "Supports Instagram Reels, videos, and public image posts (no cookies required)."
        )
        return
    await handle_inspect(message, message.from_user.id, url)
