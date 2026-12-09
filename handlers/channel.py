from __future__ import annotations

import pytz
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.permissions import is_bot_admin
from bot.utils import escape_html, extract_command_args, parse_user_datetime
from jobs.scheduled_jobs import schedule_channel_post

router = Router(name="channel")
router.message.filter(FeatureEnabledFilter("feature_channel"))


async def _can_manage_channel(message: Message, channel_id: str) -> bool:
    if not message.from_user:
        return False
    if is_bot_admin(message.from_user.id):
        return True
    try:
        member = await message.bot.get_chat_member(channel_id, message.from_user.id)
        return member.status in {"creator", "administrator"}
    except Exception:
        return False


@router.message(Command("channelformat"))
async def cmd_channel_format(message: Message) -> None:
    await message.answer(
        "<b>Channel Autoposting Guide</b>\n\n"
        "1. Add this bot as an administrator in your channel with <i>Post Messages</i> permission.\n"
        "2. Publish immediately:\n"
        "   <code>/channelpost @yourchannel | Announcement text</code>\n"
        "3. Schedule for later:\n"
        "   <code>/schedulepost @yourchannel | +2h | Scheduled update!</code>"
    )


@router.message(Command("channelpost"))
async def cmd_channel_post(message: Message) -> None:
    raw = extract_command_args(message.text)
    if "|" not in raw:
        await message.answer("Usage: <code>/channelpost @channel_or_id | Message text</code>")
        return
    channel_id, body = [p.strip() for p in raw.split("|", 1)]
    if not await _can_manage_channel(message, channel_id):
        await message.answer("You must be an administrator of that channel (or bot admin) to post.")
        return

    try:
        if message.reply_to_message and message.reply_to_message.photo:
            photo_id = message.reply_to_message.photo[-1].file_id
            await message.bot.send_photo(chat_id=channel_id, photo=photo_id, caption=body)
        else:
            await message.bot.send_message(chat_id=channel_id, text=body)
        await message.answer(f"Published post to <code>{escape_html(channel_id)}</code>.")
    except Exception as exc:
        await message.answer(f"Failed to post to channel: {escape_html(exc)}")


@router.message(Command("schedulepost"))
async def cmd_schedule_post(message: Message) -> None:
    if not message.from_user:
        return
    raw = extract_command_args(message.text)
    parts = [p.strip() for p in raw.split("|", 2)]
    if len(parts) != 3:
        await message.answer(
            "Usage: <code>/schedulepost @channel_or_id | +1h | Post content</code>"
        )
        return
    channel_id, when_str, body = parts
    if not await _can_manage_channel(message, channel_id):
        await message.answer("You must be an administrator of that channel (or bot admin) to schedule posts.")
        return

    user = await db.users.get_by_id(message.from_user.id)
    tz_name = user.timezone if user and user.timezone else "UTC"
    run_at = parse_user_datetime(when_str, tz_name)
    if not run_at:
        await message.answer("Invalid schedule time. Try <code>+30m</code>, <code>18:00</code>, or <code>YYYY-MM-DD HH:MM</code>.")
        return

    media_id = None
    if message.reply_to_message and message.reply_to_message.photo:
        media_id = message.reply_to_message.photo[-1].file_id

    post = await db.channels.schedule_post(
        user_id=message.from_user.id,
        channel_id=channel_id,
        content=body,
        schedule_at=run_at,
        media_file_id=media_id,
    )
    schedule_channel_post(post)
    local_str = run_at.astimezone(pytz.timezone(tz_name)).strftime("%Y-%m-%d %H:%M %Z")
    await message.answer(
        f"Channel post <b>#{post.id}</b> scheduled for <code>{escape_html(local_str)}</code>."
    )
