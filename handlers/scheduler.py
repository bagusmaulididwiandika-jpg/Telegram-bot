from __future__ import annotations

import pytz
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.scheduler import scheduler_manager
from bot.utils import escape_html, extract_command_args, parse_user_datetime
from jobs.reminder_jobs import schedule_reminder_in_apscheduler

router = Router(name="scheduler")
router.message.filter(FeatureEnabledFilter("feature_scheduler"))


@router.message(Command("schedule", "announce"))
async def cmd_schedule_message(message: Message) -> None:
    if not message.from_user:
        return
    raw = extract_command_args(message.text)
    if "|" not in raw:
        await message.answer(
            "<b>Scheduled Messages & Announcements</b>\n\n"
            "Usage:\n"
            "• <code>/schedule +30m | Meeting starts now!</code>\n"
            "• <code>/announce 2026-12-31 23:55 | Happy New Year!</code>\n"
            "• <code>/cancelschedule &lt;id&gt;</code> — Cancel a scheduled message"
        )
        return

    when_part, body = [p.strip() for p in raw.split("|", 1)]
    user = await db.users.get_by_id(message.from_user.id)
    tz_name = user.timezone if user and user.timezone else "UTC"
    run_at = parse_user_datetime(when_part, tz_name)
    if not run_at or not body:
        await message.answer("Invalid date/time or empty message body.")
        return

    sched_type = "announcement" if (message.text or "").startswith("/announce") else "once"
    rem = await db.reminders.create(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        message=body,
        schedule_type=sched_type,
        run_at=run_at,
        tz_name=tz_name,
    )
    schedule_reminder_in_apscheduler(rem)
    local_dt = run_at.astimezone(pytz.timezone(tz_name)).strftime("%Y-%m-%d %H:%M %Z")
    await message.answer(
        f"Scheduled <b>#{rem.id}</b> ({sched_type}) for <code>{escape_html(local_dt)}</code>."
    )


@router.message(Command("cancelschedule"))
async def cmd_cancel_schedule(message: Message) -> None:
    if not message.from_user:
        return
    arg = extract_command_args(message.text)
    if not arg.isdigit():
        await message.answer("Usage: <code>/cancelschedule &lt;id&gt;</code>")
        return
    rem_id = int(arg)
    ok = await db.reminders.delete(rem_id, message.from_user.id)
    if ok:
        scheduler_manager.remove_job_safe(f"reminder_{rem_id}")
        await message.answer(f"Scheduled item <b>#{rem_id}</b> cancelled.")
    else:
        await message.answer("Scheduled item not found.")
