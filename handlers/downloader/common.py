from __future__ import annotations

import uuid

from aiogram.enums import ChatAction
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InputMediaPhoto, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.database import db
from bot.logger import logger
from bot.utils import escape_html, format_bytes, format_duration
from config import settings
from services.downloader_service import (
    MediaInfo,
    detect_platform_key,
    downloader_service,
)
from services.storage_service import storage_service

# Ephemeral short token -> (owner_user_id, url, platform_key)
PENDING_URLS: dict[str, tuple[int, str, str]] = {}


def build_quality_keyboard(token: str, info: MediaInfo) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for q in info.video_qualities:
        builder.button(text=f"MP4 ({q})", callback_data=f"dl:v:{q}:{token}")
    for aq in info.audio_qualities:
        label = f"MP3 ({aq}kbps)" if aq.isdigit() else "Audio (Best)"
        builder.button(text=label, callback_data=f"dl:a:{aq}:{token}")
    if info.has_images:
        img_label = f"🖼 Gambar ({info.image_count})" if info.image_count > 1 else "🖼 Download Gambar"
        builder.button(text=img_label, callback_data=f"dl:i:best:{token}")
    if info.is_direct and not info.video_qualities and not info.audio_qualities and not info.has_images:
        builder.button(text="📥 Download File", callback_data=f"dl:d:raw:{token}")
    builder.button(text="❌ Batal", callback_data="menu:home")
    builder.adjust(2)
    return builder.as_markup()


async def present_url_options(
    message: Message,
    user_id: int,
    url: str,
    platform_key: str | None = None,
    supports_cookies: bool = True,
) -> None:
    key = platform_key or detect_platform_key(url)
    status = await message.answer("🔍 Memeriksa link media...")
    info, err = await downloader_service.inspect_url(url, platform_key=key)
    if not info:
        await status.edit_text(escape_html(err))
        return

    token = uuid.uuid4().hex[:10]
    PENDING_URLS[token] = (user_id, url, key)
    if len(PENDING_URLS) > 500:
        oldest_key = next(iter(PENDING_URLS))
        PENDING_URLS.pop(oldest_key, None)

    duration_line = f"• ⏱ <b>Durasi:</b> <code>{format_duration(info.duration)}</code>\n" if info.duration else ""
    uploader_line = f"• 👤 <b>Kreator:</b> {escape_html(info.uploader)}\n" if info.uploader else ""
    images_line = f"• 🖼 <b>Jumlah Gambar:</b> <code>{info.image_count}</code>\n" if info.has_images else ""

    if not supports_cookies or key == "instagram":
        cookie_line = "• 🍪 <b>Cookies:</b> <code>nonaktif (tidak perlu)</code>\n"
    else:
        cookie_file = downloader_service.get_cookie_file(key)
        cookie_status = f"aktif ({cookie_file.name})" if cookie_file else "belum diisi"
        cookie_line = f"• 🍪 <b>Cookies:</b> <code>{escape_html(cookie_status)}</code>\n"

    text = (
        f"🎬 <b>{escape_html(info.title)}</b>\n\n"
        f"• 🌐 <b>Platform:</b> <code>{escape_html(info.platform)}</code>\n"
        f"{duration_line}"
        f"{uploader_line}"
        f"{images_line}"
        f"{cookie_line}"
        f"• 📦 <b>Maks Ukuran:</b> <code>{settings.max_download_size_mb} MB</code>\n\n"
        "Pilih format download di bawah:"
    )
    await status.edit_text(text, reply_markup=build_quality_keyboard(token, info))


async def execute_and_send_media(
    target_msg: Message,
    user_id: int,
    url: str,
    mode: str,
    quality: str,
    platform_key: str | None = None,
) -> None:
    key = platform_key or detect_platform_key(url)
    progress_msg = await target_msg.answer("⏳ Menyiapkan download...")

    async def _progress(text: str) -> None:
        try:
            await progress_msg.edit_text(escape_html(text))
        except Exception:
            pass

    result, err = await downloader_service.download_media(
        url=url,
        mode=mode,
        quality=quality,
        progress_cb=_progress,
        platform_key=key,
    )
    if not result:
        await db.stats.log_download(user_id, url, key, mode, "failed", None)
        await progress_msg.edit_text(escape_html(err))
        return

    try:
        await progress_msg.edit_text(
            f"📤 Mengunggah <b>{escape_html(result.title)}</b> ({format_bytes(result.file_size)})..."
        )
        caption = f"<b>{escape_html(result.title)}</b>\nPlatform: <code>{escape_html(result.platform)}</code>"

        if result.media_type == "photo":
            files = result.file_paths or [result.file_path]
            await target_msg.bot.send_chat_action(target_msg.chat.id, ChatAction.UPLOAD_PHOTO)
            if len(files) == 1:
                try:
                    await target_msg.answer_photo(FSInputFile(files[0]), caption=caption)
                except Exception:
                    await target_msg.answer_document(FSInputFile(files[0]), caption=caption)
            else:
                # Telegram media group accepts up to 10 items per batch
                for start in range(0, len(files), 10):
                    batch = files[start : start + 10]
                    media_group = [
                        InputMediaPhoto(
                            media=FSInputFile(path),
                            caption=caption if (start == 0 and idx == 0) else None,
                        )
                        for idx, path in enumerate(batch)
                    ]
                    try:
                        await target_msg.answer_media_group(media_group)
                    except Exception as batch_exc:
                        logger.warning("Media group upload failed (%s), sending individually", batch_exc)
                        for idx, path in enumerate(batch):
                            item_caption = caption if (start == 0 and idx == 0) else None
                            try:
                                await target_msg.answer_photo(FSInputFile(path), caption=item_caption)
                            except Exception:
                                await target_msg.answer_document(FSInputFile(path), caption=item_caption)
        elif result.media_type == "audio":
            await target_msg.bot.send_chat_action(target_msg.chat.id, ChatAction.UPLOAD_VOICE)
            await target_msg.answer_audio(FSInputFile(result.file_path), caption=caption, title=result.title)
        elif result.media_type == "video":
            await target_msg.bot.send_chat_action(target_msg.chat.id, ChatAction.UPLOAD_VIDEO)
            await target_msg.answer_video(
                FSInputFile(result.file_path), caption=caption, supports_streaming=True
            )
        else:
            await target_msg.bot.send_chat_action(target_msg.chat.id, ChatAction.UPLOAD_DOCUMENT)
            await target_msg.answer_document(FSInputFile(result.file_path), caption=caption)

        await db.users.increment_downloads(user_id)
        await db.stats.log_download(
            user_id, url, result.platform, mode, "success", result.file_size
        )
        await progress_msg.delete()
    except Exception as exc:
        logger.error("Failed sending downloaded media: %s", exc)
        await db.stats.log_download(user_id, url, result.platform, mode, "upload_failed", result.file_size)
        await progress_msg.edit_text(f"Upload failed: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(result.job_dir)
