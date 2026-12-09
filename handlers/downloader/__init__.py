from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import DownloadStates
from bot.utils import extract_command_args, extract_first_url, safe_edit_or_send
from config import settings
from handlers.downloader import facebook, instagram, other, tiktok, youtube
from handlers.downloader.common import PENDING_URLS
from services.downloader_service import detect_platform_key

router = Router(name="downloader")
router.message.filter(FeatureEnabledFilter("feature_downloader"))
router.callback_query.filter(FeatureEnabledFilter("feature_downloader"))

# Include per-platform routers
router.include_routers(
    youtube.router,
    tiktok.router,
    instagram.router,
    facebook.router,
    other.router,
)

_PLATFORM_HANDLERS = {
    "youtube": youtube,
    "tiktok": tiktok,
    "instagram": instagram,
    "facebook": facebook,
}


async def _dispatch_inspect(message: Message, user_id: int, url: str) -> None:
    key = detect_platform_key(url)
    handler = _PLATFORM_HANDLERS.get(key)
    if handler is not None:
        await handler.handle_inspect(message, user_id, url)
    else:
        await other.handle_inspect(message, user_id, url, platform_key=key)


async def _dispatch_download(
    target_msg: Message,
    user_id: int,
    url: str,
    mode: str,
    quality: str,
    platform_key: str | None = None,
) -> None:
    key = platform_key or detect_platform_key(url)
    handler = _PLATFORM_HANDLERS.get(key)
    if handler is not None:
        await handler.handle_download(target_msg, user_id, url, mode=mode, quality=quality)
    else:
        await other.handle_download(
            target_msg, user_id, url, mode=mode, quality=quality, platform_key=key
        )


@router.message(Command("dl", "download"))
async def cmd_download(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return
    args = extract_command_args(message.text)
    url = extract_first_url(args)
    if not url:
        await state.set_state(DownloadStates.waiting_for_url)
        await message.answer(
            "🎬 Kirim link media publik (YouTube, TikTok video/slide, Instagram, Facebook, Twitter/X, Pinterest, Reddit, atau link gambar/file langsung):",
            reply_markup=back_to_menu_keyboard("menu:home"),
        )
        return
    await _dispatch_inspect(message, message.from_user.id, url)


@router.message(Command("mp3"))
async def cmd_mp3(message: Message) -> None:
    if not message.from_user:
        return
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/mp3 &lt;public_media_url&gt;</code>")
        return
    await _dispatch_download(message, message.from_user.id, url, mode="audio", quality="192")


@router.message(Command("mp4"))
async def cmd_mp4(message: Message) -> None:
    if not message.from_user:
        return
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/mp4 &lt;public_media_url&gt;</code>")
        return
    await _dispatch_download(message, message.from_user.id, url, mode="video", quality="720p")


@router.message(Command("img", "photo"))
async def cmd_image(message: Message) -> None:
    if not message.from_user:
        return
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer(
            "Usage: <code>/img &lt;public_media_url&gt;</code>\n"
            "Downloads images or photo slides (e.g. TikTok slide, Instagram photo, direct image URL)."
        )
        return
    await _dispatch_download(message, message.from_user.id, url, mode="image", quality="best")


@router.callback_query(F.data == "menu:downloader")
async def cb_menu_downloader(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(DownloadStates.waiting_for_url)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🎬 <b>Media Downloader</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Kirim link publik dari YouTube, TikTok (video &amp; foto slide), Instagram (video &amp; foto), "
            "Facebook, Twitter/X, Pinterest, Reddit, atau link gambar/file langsung.\n\n"
            "⚡ Perintah cepat: <code>/dl</code>, <code>/img</code>, <code>/mp3</code>, <code>/mp4</code>, "
            "<code>/yt</code>, <code>/tt</code>, <code>/ig</code>, <code>/fb</code>\n"
            f"📦 Maks ukuran file: <code>{settings.max_download_size_mb} MB</code>",
            reply_markup=back_to_menu_keyboard("menu:home"),
        )
    await callback.answer()


@router.message(DownloadStates.waiting_for_url)
async def state_download_url(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return
    url = extract_first_url(message.text)
    if not url:
        await message.answer("⚠️ Kirim URL http:// atau https:// yang valid (atau ketik /cancel).")
        return
    await state.clear()
    await _dispatch_inspect(message, message.from_user.id, url)


@router.callback_query(F.data.startswith("dl:"))
async def cb_download_choice(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":", 3)
    if len(parts) != 4:
        await callback.answer("Invalid selection.", show_alert=True)
        return
    _, mode_code, quality, token = parts
    entry = PENDING_URLS.get(token)
    if not entry:
        await callback.answer("Download session expired. Please send the URL again.", show_alert=True)
        return
    owner_id, url, platform_key = entry
    if callback.from_user.id != owner_id:
        await callback.answer("This download menu belongs to another user.", show_alert=True)
        return

    mode_map = {
        "a": "audio",
        "d": "direct",
        "i": "image",
        "v": "video",
    }
    mode = mode_map.get(mode_code, "video")
    await callback.answer("Starting download...")
    if callback.message:
        await _dispatch_download(
            callback.message,
            owner_id,
            url,
            mode=mode,
            quality=quality,
            platform_key=platform_key,
        )
