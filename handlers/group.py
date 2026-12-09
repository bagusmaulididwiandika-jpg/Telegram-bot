from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import ChatMemberUpdatedFilter, Command, IS_MEMBER, IS_NOT_MEMBER
from aiogram.types import ChatMemberUpdated, ChatPermissions, Message

from bot.database import db
from bot.filters import FeatureEnabledFilter, GroupAdminFilter
from bot.permissions import is_group_admin
from bot.utils import escape_html, extract_command_args

router = Router(name="group")
router.message.filter(FeatureEnabledFilter("feature_group"))

_GROUP_FLOOD_TRACKER: dict[tuple[int, int], list[float]] = {}
_LINK_RE = re.compile(r"(https?://|t\.me/|telegram\.me/)", re.IGNORECASE)


@router.chat_member(ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def on_member_join(event: ChatMemberUpdated) -> None:
    if event.chat.type not in {ChatType.GROUP, ChatType.SUPERGROUP}:
        return
    cfg = await db.groups.get_or_create(event.chat.id, event.chat.title or "")
    if not cfg.welcome_enabled:
        return
    user = event.new_chat_member.user
    mention = f"<a href=\"tg://user?id={user.id}\">{escape_html(user.first_name)}</a>"
    text = (
        cfg.welcome_message.replace("{mention}", mention)
        .replace("{name}", escape_html(user.first_name))
        .replace("{title}", escape_html(event.chat.title or "this group"))
    )
    await event.bot.send_message(chat_id=event.chat.id, text=text)


@router.chat_member(ChatMemberUpdatedFilter(IS_MEMBER >> IS_NOT_MEMBER))
async def on_member_leave(event: ChatMemberUpdated) -> None:
    if event.chat.type not in {ChatType.GROUP, ChatType.SUPERGROUP}:
        return
    cfg = await db.groups.get_or_create(event.chat.id, event.chat.title or "")
    if not cfg.goodbye_enabled:
        return
    user = event.old_chat_member.user
    await event.bot.send_message(
        chat_id=event.chat.id,
        text=f"{escape_html(user.first_name)} has left the group.",
    )


@router.message(Command("rules"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_rules(message: Message) -> None:
    cfg = await db.groups.get_or_create(message.chat.id, message.chat.title or "")
    await message.answer(f"<b>Group Rules</b>\n\n{escape_html(cfg.rules_text)}")


@router.message(Command("setrules"), GroupAdminFilter())
async def cmd_set_rules(message: Message) -> None:
    text = extract_command_args(message.text)
    if not text:
        await message.answer("Usage: <code>/setrules Be kind and avoid spam.</code>")
        return
    await db.groups.update_config(message.chat.id, rules_text=text, title=message.chat.title or "")
    await message.answer("Group rules updated.")


@router.message(Command("setwelcome"), GroupAdminFilter())
async def cmd_set_welcome(message: Message) -> None:
    text = extract_command_args(message.text)
    if not text:
        await message.answer(
            "Usage: <code>/setwelcome Welcome {mention} to {title}!</code>\n"
            "Use <code>/setwelcome off</code> to disable."
        )
        return
    if text.lower() == "off":
        await db.groups.update_config(message.chat.id, welcome_enabled=False)
        await message.answer("Welcome messages disabled.")
        return
    await db.groups.update_config(message.chat.id, welcome_enabled=True, welcome_message=text)
    await message.answer("Welcome message updated.")


@router.message(Command("antispam"), GroupAdminFilter())
async def cmd_antispam(message: Message) -> None:
    arg = extract_command_args(message.text).lower()
    cfg = await db.groups.get_or_create(message.chat.id, message.chat.title or "")
    new_val = arg in {"on", "true", "1"} if arg in {"on", "off", "true", "false", "1", "0"} else not cfg.anti_spam_enabled
    await db.groups.update_config(message.chat.id, anti_spam_enabled=new_val)
    await message.answer(f"Anti-spam protection is now <b>{'ON' if new_val else 'OFF'}</b>.")


@router.message(Command("warn"), GroupAdminFilter())
async def cmd_warn(message: Message) -> None:
    if not message.reply_to_message or not message.reply_to_message.from_user or not message.from_user:
        await message.answer("Reply to a member's message with <code>/warn [reason]</code>.")
        return
    target = message.reply_to_message.from_user
    if await is_group_admin(message.bot, message.chat.id, target.id):
        await message.answer("Cannot warn a group administrator.")
        return
    reason = extract_command_args(message.text) or "Rule violation"
    cfg = await db.groups.get_or_create(message.chat.id, message.chat.title or "")
    count = await db.groups.add_warning(message.chat.id, target.id, message.from_user.id, reason)
    if count >= cfg.max_warns:
        try:
            await message.bot.ban_chat_member(message.chat.id, target.id)
            await db.groups.clear_warnings(message.chat.id, target.id)
            await message.answer(
                f"{escape_html(target.first_name)} reached <b>{count}/{cfg.max_warns}</b> warnings and was banned."
            )
            return
        except Exception as exc:
            await message.answer(f"Warning recorded ({count}/{cfg.max_warns}), but ban failed: {escape_html(exc)}")
            return
    await message.answer(
        f"Warned {escape_html(target.first_name)} (<b>{count}/{cfg.max_warns}</b>).\nReason: {escape_html(reason)}"
    )


@router.message(Command("warns"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_warns(message: Message) -> None:
    target = message.reply_to_message.from_user if message.reply_to_message else message.from_user
    if not target:
        return
    cfg = await db.groups.get_or_create(message.chat.id, message.chat.title or "")
    count = await db.groups.get_warning_count(message.chat.id, target.id)
    await message.answer(f"{escape_html(target.first_name)} has <b>{count}/{cfg.max_warns}</b> warning(s).")


@router.message(Command("clearwarns"), GroupAdminFilter())
async def cmd_clear_warns(message: Message) -> None:
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.answer("Reply to a member's message with /clearwarns.")
        return
    target = message.reply_to_message.from_user
    await db.groups.clear_warnings(message.chat.id, target.id)
    await message.answer(f"Cleared warnings for {escape_html(target.first_name)}.")


@router.message(Command("mute"), GroupAdminFilter())
async def cmd_mute(message: Message) -> None:
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.answer("Reply to a user's message with <code>/mute [minutes]</code>.")
        return
    target = message.reply_to_message.from_user
    arg = extract_command_args(message.text)
    mins = int(arg) if arg.isdigit() else 60
    until = datetime.now(timezone.utc) + timedelta(minutes=max(1, mins))
    try:
        await message.bot.restrict_chat_member(
            chat_id=message.chat.id,
            user_id=target.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=until,
        )
        await message.answer(f"Muted {escape_html(target.first_name)} for {mins} minute(s).")
    except Exception as exc:
        await message.answer(f"Mute failed: {escape_html(exc)}")


@router.message(Command("unmute"), GroupAdminFilter())
async def cmd_unmute(message: Message) -> None:
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.answer("Reply to a user's message with /unmute.")
        return
    target = message.reply_to_message.from_user
    try:
        await message.bot.restrict_chat_member(
            chat_id=message.chat.id,
            user_id=target.id,
            permissions=ChatPermissions(
                can_send_messages=True,
                can_send_audios=True,
                can_send_documents=True,
                can_send_photos=True,
                can_send_videos=True,
                can_send_other_messages=True,
            ),
        )
        await message.answer(f"Unmuted {escape_html(target.first_name)}.")
    except Exception as exc:
        await message.answer(f"Unmute failed: {escape_html(exc)}")


@router.message(Command("kick"), GroupAdminFilter())
async def cmd_kick(message: Message) -> None:
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.answer("Reply to a user's message with /kick.")
        return
    target = message.reply_to_message.from_user
    try:
        await message.bot.ban_chat_member(message.chat.id, target.id)
        await message.bot.unban_chat_member(message.chat.id, target.id)
        await message.answer(f"Kicked {escape_html(target.first_name)}.")
    except Exception as exc:
        await message.answer(f"Kick failed: {escape_html(exc)}")


@router.message(Command("banmember"), GroupAdminFilter())
async def cmd_ban_member(message: Message) -> None:
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.answer("Reply to a user's message with /banmember.")
        return
    target = message.reply_to_message.from_user
    try:
        await message.bot.ban_chat_member(message.chat.id, target.id)
        await message.answer(f"Banned {escape_html(target.first_name)} from the group.")
    except Exception as exc:
        await message.answer(f"Ban failed: {escape_html(exc)}")


@router.message(Command("pin"), GroupAdminFilter())
async def cmd_pin(message: Message) -> None:
    if not message.reply_to_message:
        await message.answer("Reply to a message with /pin.")
        return
    try:
        await message.bot.pin_chat_message(
            chat_id=message.chat.id, message_id=message.reply_to_message.message_id
        )
        await message.answer("Message pinned.")
    except Exception as exc:
        await message.answer(f"Pin failed: {escape_html(exc)}")


@router.message(F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}), F.text)
async def group_antispam_guard(message: Message) -> None:
    if not message.from_user or not message.text or message.text.startswith("/"):
        return
    cfg = await db.groups.get_or_create(message.chat.id, message.chat.title or "")
    if not cfg.anti_spam_enabled:
        return
    if await is_group_admin(message.bot, message.chat.id, message.from_user.id):
        return

    # Flood detection: > 5 messages in 6 seconds
    key = (message.chat.id, message.from_user.id)
    now = time.monotonic()
    timestamps = [t for t in _GROUP_FLOOD_TRACKER.get(key, []) if now - t < 6.0]
    timestamps.append(now)
    _GROUP_FLOOD_TRACKER[key] = timestamps

    is_flood = len(timestamps) > 5
    has_link = bool(_LINK_RE.search(message.text))
    if is_flood or has_link:
        try:
            await message.delete()
        except Exception:
            pass
        reason = "Flooding" if is_flood else "Unauthorized link"
        await message.answer(
            f"{escape_html(message.from_user.first_name)}, message removed ({reason})."
        )
