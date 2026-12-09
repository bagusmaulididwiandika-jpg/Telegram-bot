from __future__ import annotations

import pytz
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.scheduler import scheduler_manager
from bot.states import ReminderStates
from bot.utils import escape_html, extract_command_args, parse_user_datetime, safe_edit_or_send
from jobs.reminder_jobs import schedule_reminder_in_apscheduler

router = Router(name="reminders")
router.message.filter(FeatureEnabledFilter("feature_scheduler"))
router.callback_query.filter(FeatureEnabledFilter("feature_scheduler"))


def _reminders_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="New Reminder", callback_data="rem:new")
    builder.button(text="My Reminders", callback_data="rem:list")
    builder.button(text="New Birthday", callback_data="rem:type:birthday")
    builder.button(text="Main Menu", callback_data="menu:home")
    builder.adjust(2, 2)
    return builder.as_markup()


def _schedule_type_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="One-Time", callback_data="rem:type:once")
    builder.button(text="Daily", callback_data="rem:type:daily")
    builder.button(text="Weekly", callback_data="rem:type:weekly")
    builder.button(text="Monthly", callback_data="rem:type:monthly")
    builder.button(text="Birthday (Yearly)", callback_data="rem:type:birthday")
    builder.button(text="Cancel", callback_data="menu:reminders")
    builder.adjust(2, 2, 2)
    return builder.as_markup()


async def _get_user_tz(user_id: int) -> str:
    u = await db.users.get_by_id(user_id)
    return (u.timezone if u and u.timezone else "UTC")


async def _render_reminder_list(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    items = await db.reminders.list_by_user(user_id, active_only=True)
    tz_name = await _get_user_tz(user_id)
    tz = pytz.timezone(tz_name)
    if not items:
        return "You have no active reminders.", _reminders_menu_keyboard()

    lines = [f"<b>Active Reminders ({len(items)})</b> — <i>TZ: {escape_html(tz_name)}</i>\n"]
    builder = InlineKeyboardBuilder()
    for r in items[:10]:
        local_dt = r.run_at.astimezone(tz).strftime("%Y-%m-%d %H:%M")
        lines.append(
            f"• <b>#{r.id}</b> [{escape_html(r.schedule_type)}] <code>{local_dt}</code>\n"
            f"  {escape_html(r.message[:100])}"
        )
        builder.button(text=f"Edit #{r.id}", callback_data=f"rem:edit:{r.id}")
        builder.button(text=f"Del #{r.id}", callback_data=f"rem:del:{r.id}")
    builder.button(text="New Reminder", callback_data="rem:new")
    builder.button(text="Main Menu", callback_data="menu:home")
    builder.adjust(2)
    return "\n".join(lines), builder.as_markup()


@router.callback_query(F.data == "menu:reminders")
async def cb_menu_reminders(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "⏳ <b>Pengingat &amp; Jadwal</b>\n\n"
            "Buat pengingat sekali, harian, mingguan, bulanan, atau ulang tahun sesuai zona waktumu.\n"
            "Format cepat: <code>/remind +30m | Istirahat sebentar</code>",
            reply_markup=_reminders_menu_keyboard(),
        )
    await callback.answer()


@router.message(Command("remind", "birthday"))
async def cmd_remind(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return
    is_birthday = (message.text or "").startswith("/birthday")
    raw = extract_command_args(message.text)

    if "|" in raw:
        when_part, msg_part = [p.strip() for p in raw.split("|", 1)]
        tz_name = await _get_user_tz(message.from_user.id)
        run_at = parse_user_datetime(when_part, tz_name)
        if not run_at or not msg_part:
            await message.answer(
                "Invalid date/time. Examples: <code>+15m</code>, <code>+2h</code>, "
                "<code>18:30</code>, <code>2026-12-31 09:00</code>"
            )
            return
        sched_type = "birthday" if is_birthday else "once"
        rem = await db.reminders.create(
            user_id=message.from_user.id,
            chat_id=message.chat.id,
            message=msg_part,
            schedule_type=sched_type,
            run_at=run_at,
            tz_name=tz_name,
        )
        schedule_reminder_in_apscheduler(rem)
        local_str = run_at.astimezone(pytz.timezone(tz_name)).strftime("%Y-%m-%d %H:%M %Z")
        await message.answer(
            f"Reminder <b>#{rem.id}</b> scheduled ({sched_type}) for <code>{escape_html(local_str)}</code>."
        )
        return

    await state.clear()
    if is_birthday:
        await state.update_data(schedule_type="birthday")
        await state.set_state(ReminderStates.waiting_for_message)
        await message.answer("Whose birthday is it? Send the reminder message (e.g., <i>Alex's Birthday</i>):")
    else:
        await state.set_state(ReminderStates.waiting_for_schedule_type)
        await message.answer("Choose a reminder schedule type:", reply_markup=_schedule_type_keyboard())


@router.message(Command("reminders"))
async def cmd_reminders_list(message: Message) -> None:
    if not message.from_user:
        return
    text, kb = await _render_reminder_list(message.from_user.id)
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "rem:list")
async def cb_rem_list(callback: CallbackQuery) -> None:
    text, kb = await _render_reminder_list(callback.from_user.id)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data == "rem:new")
async def cb_rem_new(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ReminderStates.waiting_for_schedule_type)
    if callback.message:
        await callback.message.edit_text(
            "Select reminder recurrence:", reply_markup=_schedule_type_keyboard()
        )
    await callback.answer()


@router.callback_query(F.data.startswith("rem:type:"))
async def cb_rem_type(callback: CallbackQuery, state: FSMContext) -> None:
    sched_type = (callback.data or "").split(":")[-1]
    await state.update_data(schedule_type=sched_type)
    await state.set_state(ReminderStates.waiting_for_message)
    if callback.message:
        await callback.message.edit_text(
            f"Selected: <b>{escape_html(sched_type.title())}</b>\nSend the reminder message text:",
            reply_markup=back_to_menu_keyboard("menu:reminders"),
        )
    await callback.answer()


@router.message(ReminderStates.waiting_for_message)
async def state_rem_message(message: Message, state: FSMContext) -> None:
    if not message.text or not message.from_user:
        return
    await state.update_data(message=message.text.strip())
    await state.set_state(ReminderStates.waiting_for_datetime)
    tz_name = await _get_user_tz(message.from_user.id)
    await message.answer(
        f"Now send the date/time (in <code>{escape_html(tz_name)}</code>):\n"
        "Examples: <code>+10m</code>, <code>+2h</code>, <code>09:30</code>, <code>2026-12-25 08:00</code>"
    )


@router.message(ReminderStates.waiting_for_datetime)
async def state_rem_datetime(message: Message, state: FSMContext) -> None:
    if not message.text or not message.from_user:
        return
    tz_name = await _get_user_tz(message.from_user.id)
    run_at = parse_user_datetime(message.text, tz_name)
    if not run_at:
        await message.answer(
            "Could not parse date/time. Try <code>+15m</code>, <code>14:00</code>, or <code>YYYY-MM-DD HH:MM</code>."
        )
        return
    data = await state.get_data()
    sched_type = str(data.get("schedule_type") or "once")
    rem_msg = str(data.get("message") or "Reminder")
    await state.clear()

    rem = await db.reminders.create(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        message=rem_msg,
        schedule_type=sched_type,
        run_at=run_at,
        tz_name=tz_name,
    )
    schedule_reminder_in_apscheduler(rem)
    local_str = run_at.astimezone(pytz.timezone(tz_name)).strftime("%Y-%m-%d %H:%M %Z")
    await message.answer(
        f"Reminder <b>#{rem.id}</b> ({escape_html(sched_type)}) saved for <code>{escape_html(local_str)}</code>.",
        reply_markup=_reminders_menu_keyboard(),
    )


@router.callback_query(F.data.startswith("rem:del:"))
async def cb_rem_delete(callback: CallbackQuery) -> None:
    rem_id = int((callback.data or "").split(":")[-1])
    ok = await db.reminders.delete(rem_id, callback.from_user.id)
    if ok:
        scheduler_manager.remove_job_safe(f"reminder_{rem_id}")
        await callback.answer("Reminder deleted.")
    else:
        await callback.answer("Reminder not found.", show_alert=True)
    text, kb = await _render_reminder_list(callback.from_user.id)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb)


@router.callback_query(F.data.startswith("rem:edit:"))
async def cb_rem_edit(callback: CallbackQuery, state: FSMContext) -> None:
    rem_id = int((callback.data or "").split(":")[-1])
    await state.update_data(edit_reminder_id=rem_id)
    await state.set_state(ReminderStates.waiting_for_edit_text)
    if callback.message:
        await callback.message.edit_text(
            f"Send the new text for Reminder <b>#{rem_id}</b>:",
            reply_markup=back_to_menu_keyboard("rem:list"),
        )
    await callback.answer()


@router.message(ReminderStates.waiting_for_edit_text)
async def state_rem_edit_text(message: Message, state: FSMContext) -> None:
    if not message.text or not message.from_user:
        return
    data = await state.get_data()
    rem_id = int(data.get("edit_reminder_id", 0))
    await state.clear()
    ok = await db.reminders.update_message(rem_id, message.from_user.id, message.text.strip())
    await message.answer(
        f"Reminder <b>#{rem_id}</b> updated." if ok else "Reminder not found.",
        reply_markup=_reminders_menu_keyboard(),
    )
