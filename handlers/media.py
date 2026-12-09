from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.utils import escape_html, format_bytes, format_duration
from services.downloader_service import has_ffmpeg

router = Router(name="media")


@router.message(Command("mediainfo"))
async def cmd_media_info(message: Message) -> None:
    target = message.reply_to_message or message
    lines = ["<b>Media Inspection</b>\n"]

    if target.video:
        v = target.video
        lines.extend(
            [
                "• <b>Type:</b> Video",
                f"• <b>Resolution:</b> <code>{v.width}x{v.height}</code>",
                f"• <b>Duration:</b> <code>{format_duration(v.duration)}</code>",
                f"• <b>MIME:</b> <code>{escape_html(v.mime_type or 'video/mp4')}</code>",
                f"• <b>Size:</b> <code>{format_bytes(v.file_size)}</code>",
                f"• <b>File ID:</b> <code>{escape_html(v.file_id)}</code>",
            ]
        )
    elif target.audio:
        a = target.audio
        lines.extend(
            [
                "• <b>Type:</b> Audio",
                f"• <b>Title:</b> {escape_html(a.title or 'Unknown')}",
                f"• <b>Performer:</b> {escape_html(a.performer or 'Unknown')}",
                f"• <b>Duration:</b> <code>{format_duration(a.duration)}</code>",
                f"• <b>MIME:</b> <code>{escape_html(a.mime_type or 'audio/mpeg')}</code>",
                f"• <b>Size:</b> <code>{format_bytes(a.file_size)}</code>",
                f"• <b>File ID:</b> <code>{escape_html(a.file_id)}</code>",
            ]
        )
    elif target.photo:
        p = target.photo[-1]
        lines.extend(
            [
                "• <b>Type:</b> Photo",
                f"• <b>Resolution:</b> <code>{p.width}x{p.height}</code>",
                f"• <b>Size:</b> <code>{format_bytes(p.file_size)}</code>",
                f"• <b>File ID:</b> <code>{escape_html(p.file_id)}</code>",
            ]
        )
    elif target.document:
        d = target.document
        lines.extend(
            [
                "• <b>Type:</b> Document",
                f"• <b>Filename:</b> {escape_html(d.file_name or 'Unnamed')}",
                f"• <b>MIME:</b> <code>{escape_html(d.mime_type or 'application/octet-stream')}</code>",
                f"• <b>Size:</b> <code>{format_bytes(d.file_size)}</code>",
                f"• <b>File ID:</b> <code>{escape_html(d.file_id)}</code>",
            ]
        )
    elif target.voice:
        vo = target.voice
        lines.extend(
            [
                "• <b>Type:</b> Voice Message",
                f"• <b>Duration:</b> <code>{format_duration(vo.duration)}</code>",
                f"• <b>Size:</b> <code>{format_bytes(vo.file_size)}</code>",
                f"• <b>File ID:</b> <code>{escape_html(vo.file_id)}</code>",
            ]
        )
    else:
        await message.answer(
            "Reply to any video, audio, photo, voice note, or document with /mediainfo to inspect it."
        )
        return

    lines.append(f"\n<i>FFmpeg available on host:</i> <code>{'Yes' if has_ffmpeg() else 'No'}</code>")
    await message.answer("\n".join(lines))
