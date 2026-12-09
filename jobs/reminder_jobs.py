from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytz
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from bot.database import db
from bot.loader import bot
from bot.logger import logger
from bot.scheduler import scheduler_manager
from bot.utils import escape_html
from database.models import Reminder


async def send_reminder_job(reminder_id: int) -> None:
    """Top-level APScheduler callback delivering a persistent reminder."""
    if bot is None:
        return
    reminder = await db.reminders.get(reminder_id)
    if not reminder or not reminder.is_active:
        scheduler_manager.remove_job_safe(f"reminder_{reminder_id}")
        return

    label_map = {
        "once": "Reminder",
        "daily": "Daily Reminder",
        "weekly": "Weekly Reminder",
        "monthly": "Monthly Reminder",
        "birthday": "Birthday Reminder",
        "announcement": "Scheduled Announcement",
    }
    header = label_map.get(reminder.schedule_type, "Reminder")
    text = f"<b>{header} (#{reminder.id})</b>\n\n{escape_html(reminder.message)}"

    try:
        await bot.send_message(chat_id=reminder.chat_id, text=text)
    except Exception as exc:
        logger.error("Failed delivering reminder #%s: %s", reminder_id, exc)

    now = datetime.now(timezone.utc)
    if reminder.schedule_type in {"once", "announcement"}:
        await db.reminders.deactivate(reminder.id)
        scheduler_manager.remove_job_safe(f"reminder_{reminder.id}")
    else:
        # Advance next estimated run_at for display accuracy
        next_run = now + timedelta(days=1)
        if reminder.schedule_type == "weekly":
            next_run = now + timedelta(weeks=1)
        elif reminder.schedule_type == "monthly":
            next_run = now + timedelta(days=30)
        elif reminder.schedule_type == "birthday":
            next_run = now + timedelta(days=365)
        await db.reminders.update_run_at(reminder.id, next_run)


def schedule_reminder_in_apscheduler(reminder: Reminder) -> None:
    """Register or update a Reminder in APScheduler."""
    job_id = f"reminder_{reminder.id}"
    run_at = reminder.run_at
    if run_at.tzinfo is None:
        run_at = run_at.replace(tzinfo=timezone.utc)

    tz = pytz.timezone(reminder.timezone or "UTC")
    local_dt = run_at.astimezone(tz)

    if reminder.schedule_type == "daily":
        trigger = CronTrigger(hour=local_dt.hour, minute=local_dt.minute, timezone=tz)
    elif reminder.schedule_type == "weekly":
        trigger = CronTrigger(
            day_of_week=local_dt.weekday(),
            hour=local_dt.hour,
            minute=local_dt.minute,
            timezone=tz,
        )
    elif reminder.schedule_type == "monthly":
        day = min(local_dt.day, 28)
        trigger = CronTrigger(day=day, hour=local_dt.hour, minute=local_dt.minute, timezone=tz)
    elif reminder.schedule_type == "birthday":
        trigger = CronTrigger(
            month=local_dt.month,
            day=local_dt.day,
            hour=local_dt.hour,
            minute=local_dt.minute,
            timezone=tz,
        )
    else:
        now = datetime.now(timezone.utc)
        target_dt = run_at if run_at > now else now + timedelta(seconds=3)
        trigger = DateTrigger(run_date=target_dt, timezone=timezone.utc)

    scheduler_manager.scheduler.add_job(
        send_reminder_job,
        trigger=trigger,
        args=[reminder.id],
        id=job_id,
        replace_existing=True,
    )


async def reconcile_reminders() -> None:
    """Ensure all active DB reminders are scheduled after bot startup."""
    reminders = await db.reminders.list_all_active()
    count = 0
    for rem in reminders:
        try:
            schedule_reminder_in_apscheduler(rem)
            count += 1
        except Exception as exc:
            logger.error("Failed reconciling reminder #%s: %s", rem.id, exc)
    logger.info("Reconciled %d active reminder(s).", count)
