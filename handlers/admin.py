from __future__ import annotations

import asyncio
import os
import platform

import psutil
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.utils.media_group import MediaGroupBuilder

from bot.database import db
from bot.filters import AdminFilter
from bot.keyboards import admin_home_keyboard, back_to_menu_keyboard
from bot.loader import get_uptime_seconds
from bot.logger import logger, read_recent_errors
from bot.states import AdminStates
from bot.utils import escape_html, extract_command_args, format_bytes, format_duration, safe_edit_or_send
from config import settings
from services.booru_service import BOORU_SITES, MAX_BOORU_COUNT, booru_service
from services.storage_service import storage_service

router = Router(name="admin")
router.message.filter(AdminFilter())
router.callback_query.filter(AdminFilter())


async def _render_stats_text() -> str:
    stats = await db.stats.get_summary()
    maintenance = await db.settings.get_bool("maintenance_mode", default=False)
    uptime = format_duration(get_uptime_seconds())
    return (
        "<b>Bot Statistics</b>\n\n"
        f"• <b>Total Users:</b> <code>{stats['total_users']}</code>\n"
        f"• <b>Active (24h):</b> <code>{stats['active_24h']}</code>\n"
        f"• <b>Banned Users:</b> <code>{stats['banned_users']}</code>\n"
        f"• <b>Total Commands:</b> <code>{stats['total_commands']}</code>\n"
        f"• <b>Total Downloads:</b> <code>{stats['total_downloads']}</code>\n"
        f"• <b>Active Reminders:</b> <code>{stats['active_reminders']}</code>\n"
        f"• <b>Saved Notes:</b> <code>{stats['total_notes']}</code>\n"
        f"• <b>Active RSS Feeds:</b> <code>{stats['active_rss']}</code>\n"
        f"• <b>Monitored Sites:</b> <code>{stats['active_monitors']}</code>\n"
        f"• <b>Maintenance Mode:</b> <code>{'ON' if maintenance else 'OFF'}</code>\n"
        f"• <b>Uptime:</b> <code>{uptime}</code>"
    )


def _render_health_text() -> str:
    cpu = psutil.cpu_percent(interval=0.1)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(str(settings.base_dir))
    proc = psutil.Process(os.getpid())
    proc_mem = proc.memory_info().rss
    db_size = 0
    if settings.is_sqlite:
        raw_path = settings.database_url.split(":///", 1)[-1]
        from pathlib import Path

        p = Path(raw_path)
        if not p.is_absolute():
            p = settings.base_dir / p
        if p.exists():
            db_size = p.stat().st_size

    return (
        "<b>System & Database Health</b>\n\n"
        f"• <b>Host OS:</b> <code>{escape_html(platform.system())} {escape_html(platform.release())}</code>\n"
        f"• <b>Python:</b> <code>{escape_html(platform.python_version())}</code>\n"
        f"• <b>CPU Usage:</b> <code>{cpu:.1f}%</code>\n"
        f"• <b>RAM Usage:</b> <code>{mem.percent:.1f}%</code> ({format_bytes(mem.used)} / {format_bytes(mem.total)})\n"
        f"• <b>Bot Process RAM:</b> <code>{format_bytes(proc_mem)}</code>\n"
        f"• <b>Disk Usage:</b> <code>{disk.percent:.1f}%</code> ({format_bytes(disk.free)} free)\n"
        f"• <b>Database Engine:</b> <code>{'SQLite' if settings.is_sqlite else 'PostgreSQL'}</code>\n"
        f"• <b>Database Size:</b> <code>{format_bytes(db_size) if db_size else 'External'}</code>\n"
        f"• <b>Uptime:</b> <code>{format_duration(get_uptime_seconds())}</code>"
    )


async def _features_keyboard() -> InlineKeyboardMarkup:
    all_settings = await db.settings.get_all()
    builder = InlineKeyboardBuilder()
    for key, val in sorted(all_settings.items()):
        if not key.startswith("feature_"):
            continue
        enabled = val.strip().lower() in {"1", "true", "yes", "on"}
        label = key.replace("feature_", "").replace("_", " ").title()
        builder.button(
            text=f"{'[ON]' if enabled else '[OFF]'} {label}",
            callback_data=f"admin:feat:{key}",
        )
    builder.button(text="Back to Admin", callback_data="admin:home")
    builder.adjust(2)
    return builder.as_markup()


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    maintenance = await db.settings.get_bool("maintenance_mode", default=False)
    await message.answer(
        "<b>Administrator Control Panel</b>\nSelect a management section:",
        reply_markup=admin_home_keyboard(maintenance),
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    await message.answer(await _render_stats_text())


@router.message(Command("logs"))
async def cmd_logs(message: Message) -> None:
    tail = read_recent_errors(35)
    await message.answer(f"<b>Recent Error Logs</b>\n\n<pre>{escape_html(tail[-3500:])}</pre>")


@router.message(Command("maintenance"))
async def cmd_maintenance(message: Message) -> None:
    arg = extract_command_args(message.text).lower()
    if arg in {"on", "true", "1"}:
        new_val = True
    elif arg in {"off", "false", "0"}:
        new_val = False
    else:
        current = await db.settings.get_bool("maintenance_mode", default=False)
        new_val = not current
    await db.settings.set("maintenance_mode", "true" if new_val else "false")
    await message.answer(f"Maintenance mode is now <b>{'ON' if new_val else 'OFF'}</b>.")


@router.message(Command("ban"))
async def cmd_ban(message: Message) -> None:
    args = extract_command_args(message.text).split(maxsplit=1)
    if not args or not args[0].lstrip("-").isdigit():
        await message.answer("Usage: <code>/ban &lt;user_id&gt; [reason]</code>")
        return
    target_id = int(args[0])
    reason = args[1] if len(args) > 1 else "Banned by administrator"
    ok = await db.users.set_ban_status(target_id, True, reason)
    if not ok:
        await message.answer(f"User <code>{target_id}</code> not found in database.")
        return
    await message.answer(f"User <code>{target_id}</code> has been banned. Reason: {escape_html(reason)}")


@router.message(Command("unban"))
async def cmd_unban(message: Message) -> None:
    arg = extract_command_args(message.text)
    if not arg.lstrip("-").isdigit():
        await message.answer("Usage: <code>/unban &lt;user_id&gt;</code>")
        return
    target_id = int(arg)
    ok = await db.users.set_ban_status(target_id, False)
    if not ok:
        await message.answer(f"User <code>{target_id}</code> not found in database.")
        return
    await message.answer(f"User <code>{target_id}</code> has been unbanned.")


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, state: FSMContext) -> None:
    text = extract_command_args(message.text)
    if not text:
        await state.set_state(AdminStates.waiting_for_broadcast)
        await message.answer(
            "Send the announcement message you want to broadcast to all active users (or /cancel):",
            reply_markup=back_to_menu_keyboard("admin:home"),
        )
        return
    await _run_broadcast(message, text)


async def _run_broadcast(message: Message, text: str) -> None:
    user_ids = await db.users.get_all_active_user_ids()
    status_msg = await message.answer(f"Broadcasting to {len(user_ids)} user(s)...")
    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await message.bot.send_message(
                chat_id=uid,
                text=f"<b>Announcement</b>\n\n{escape_html(text)}",
            )
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)
    await status_msg.edit_text(
        f"<b>Broadcast Complete</b>\n• Delivered: <code>{sent}</code>\n• Failed/Blocked: <code>{failed}</code>"
    )


@router.message(AdminStates.waiting_for_broadcast)
async def state_broadcast(message: Message, state: FSMContext) -> None:
    if not message.text:
        await message.answer("Please send plain text for the broadcast.")
        return
    await state.clear()
    await _run_broadcast(message, message.text)


@router.callback_query(F.data == "admin:home")
async def cb_admin_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    maintenance = await db.settings.get_bool("maintenance_mode", default=False)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "👁‍🗨 <b>Panel Kontrol Admin</b>\nPilih menu pengelolaan:",
            reply_markup=admin_home_keyboard(maintenance),
        )
    await callback.answer()


@router.callback_query(F.data == "admin:stats")
async def cb_admin_stats(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            await _render_stats_text(), reply_markup=back_to_menu_keyboard("admin:home")
        )
    await callback.answer()


@router.callback_query(F.data == "admin:health")
async def cb_admin_health(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            _render_health_text(), reply_markup=back_to_menu_keyboard("admin:home")
        )
    await callback.answer()


@router.callback_query(F.data == "admin:toggle_maintenance")
async def cb_admin_toggle_maint(callback: CallbackQuery) -> None:
    current = await db.settings.get_bool("maintenance_mode", default=False)
    new_val = not current
    await db.settings.set("maintenance_mode", "true" if new_val else "false")
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=admin_home_keyboard(new_val))
    await callback.answer(f"Maintenance mode: {'ON' if new_val else 'OFF'}")


@router.callback_query(F.data == "admin:features")
async def cb_admin_features(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "<b>Feature Toggles</b>\nTap a module to enable or disable it for regular users:",
            reply_markup=await _features_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:feat:"))
async def cb_admin_toggle_feature(callback: CallbackQuery) -> None:
    key = (callback.data or "").split("admin:feat:", 1)[-1]
    current = await db.settings.get_bool(key, default=True)
    await db.settings.set(key, "false" if current else "true")
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=await _features_keyboard())
    await callback.answer(f"{key} -> {'OFF' if current else 'ON'}")


@router.callback_query(F.data.startswith("admin:users:"))
async def cb_admin_users(callback: CallbackQuery) -> None:
    page = int((callback.data or "admin:users:0").split(":")[-1])
    page_size = 8
    users, total = await db.users.list_users(offset=page * page_size, limit=page_size)
    total_pages = max(1, (total + page_size - 1) // page_size)

    lines = [f"<b>Registered Users ({total}) — Page {page + 1}/{total_pages}</b>\n"]
    builder = InlineKeyboardBuilder()
    for u in users:
        uname = f"@{u.username}" if u.username else (u.first_name or "User")
        status = "BANNED" if u.is_banned else "ACTIVE"
        lines.append(
            f"• <code>{u.id}</code> | {escape_html(uname)} | cmds: {u.commands_count} | <b>{status}</b>"
        )
        action_label = f"{'Unban' if u.is_banned else 'Ban'} {u.id}"
        builder.button(text=action_label, callback_data=f"admin:ban_toggle:{u.id}:{page}")

    nav_row: list[InlineKeyboardButton] = []
    if page > 0:
        nav_row.append(InlineKeyboardButton(text="Prev", callback_data=f"admin:users:{page - 1}"))
    if page + 1 < total_pages:
        nav_row.append(InlineKeyboardButton(text="Next", callback_data=f"admin:users:{page + 1}"))
    builder.adjust(2)
    markup = builder.as_markup()
    if nav_row:
        markup.inline_keyboard.append(nav_row)
    markup.inline_keyboard.append([InlineKeyboardButton(text="Back to Admin", callback_data="admin:home")])

    if callback.message:
        await callback.message.edit_text("\n".join(lines), reply_markup=markup)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:ban_toggle:"))
async def cb_admin_ban_toggle(callback: CallbackQuery) -> None:
    parts = (callback.data or "").split(":")
    target_id = int(parts[2])
    page = int(parts[3])
    user = await db.users.get_by_id(target_id)
    if user:
        await db.users.set_ban_status(target_id, not user.is_banned, "Toggled in Admin Panel")
    callback.data = f"admin:users:{page}"
    await cb_admin_users(callback)


@router.callback_query(F.data == "admin:broadcast")
async def cb_admin_broadcast(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_for_broadcast)
    if callback.message:
        await callback.message.edit_text(
            "Send the broadcast message to deliver to all active users (or /cancel):",
            reply_markup=back_to_menu_keyboard("admin:home"),
        )
    await callback.answer()


@router.callback_query(F.data == "admin:logs")
async def cb_admin_logs(callback: CallbackQuery) -> None:
    tail = read_recent_errors(35)
    if callback.message:
        await callback.message.edit_text(
            f"<b>Recent Error Logs</b>\n\n<pre>{escape_html(tail[-3400:])}</pre>",
            reply_markup=back_to_menu_keyboard("admin:home"),
        )
    await callback.answer()


@router.callback_query(F.data == "admin:backup")
async def cb_admin_backup(callback: CallbackQuery) -> None:
    backup_path, msg = await storage_service.create_backup()
    if backup_path and callback.message:
        await callback.message.answer_document(
            FSInputFile(backup_path),
            caption="Database backup snapshot.",
        )
        await callback.answer("Backup sent.")
    else:
        await callback.answer(msg[:180], show_alert=True)


@router.callback_query(F.data == "admin:restore")
async def cb_admin_restore(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminStates.waiting_for_restore_db)
    if callback.message:
        await callback.message.edit_text(
            "Upload a valid SQLite <code>.db</code> backup file to restore the database (or /cancel):",
            reply_markup=back_to_menu_keyboard("admin:home"),
        )
    await callback.answer()


@router.message(AdminStates.waiting_for_restore_db)
async def state_admin_restore_file(message: Message, state: FSMContext) -> None:
    if not message.document:
        await message.answer("Please upload a <code>.db</code> document file (or /cancel).")
        return
    job_dir = storage_service.create_job_dir("restore")
    dest = job_dir / (message.document.file_name or "restore.db")
    try:
        await message.bot.download(message.document, destination=dest)
        ok, msg = await storage_service.restore_backup(dest)
        await state.clear()
        await message.answer(f"{'Success' if ok else 'Failed'}: {escape_html(msg)}")
    except Exception as exc:
        logger.error("Restore failed: %s", exc)
        await message.answer(f"Restore failed: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(job_dir)


@router.callback_query(F.data == "admin:booru")
async def cb_admin_booru_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    builder = InlineKeyboardBuilder()
    for site_key, label in BOORU_SITES.items():
        builder.button(text=f"🖼 {label}", callback_data=f"admin:booru_site:{site_key}")
    builder.button(text="⬅️ Kembali ke Admin", callback_data="admin:home")
    builder.adjust(2, 2, 1)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "<b>🖼 Booru Downloader (Fitur Exclusif Admin)</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "Pilih sumber situs booru untuk mengunduh gambar (maksimal 10 gambar sekaligus):",
            reply_markup=builder.as_markup(),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:booru_site:"))
async def cb_admin_booru_site(callback: CallbackQuery) -> None:
    site = (callback.data or "").split("admin:booru_site:", 1)[-1]
    if site not in BOORU_SITES:
        await callback.answer("Situs tidak valid.", show_alert=True)
        return
    builder = InlineKeyboardBuilder()
    for cnt in (1, 2, 3, 5, 8, 10):
        builder.button(text=f"{cnt} Gambar", callback_data=f"admin:booru_count:{site}:{cnt}")
    builder.button(text="⬅️ Pilih Situs Lain", callback_data="admin:booru")
    builder.adjust(3, 3, 1)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            f"<b>🖼 Booru Downloader — {escape_html(BOORU_SITES[site])}</b>\n\n"
            f"Pilih jumlah gambar yang ingin diunduh sekaligus (mentok {MAX_BOORU_COUNT}):",
            reply_markup=builder.as_markup(),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:booru_count:"))
async def cb_admin_booru_count(callback: CallbackQuery, state: FSMContext) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) < 4:
        await callback.answer("Pilihan tidak valid.", show_alert=True)
        return
    site = parts[2]
    count = booru_service.clamp_count(int(parts[3]))
    if site not in BOORU_SITES:
        await callback.answer("Situs tidak valid.", show_alert=True)
        return

    await state.set_state(AdminStates.waiting_for_booru_tags)
    await state.update_data(booru_site=site, booru_count=count)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            f"<b>🖼 {escape_html(BOORU_SITES[site])} — {count} Gambar</b>\n\n"
            "Kirim <b>tag pencarian</b> (contoh: <code>1girl solo</code>, <code>landscape</code>, "
            "atau ketik <code>latest</code> untuk postingan terbaru).\n"
            "Ketik /cancel untuk membatalkan.",
            reply_markup=back_to_menu_keyboard("admin:booru"),
        )
    await callback.answer()


@router.message(AdminStates.waiting_for_booru_tags)
async def state_admin_booru_tags(message: Message, state: FSMContext) -> None:
    tags = (message.text or "").strip()
    if not tags:
        await message.answer("Kirim teks tag pencarian atau ketik <code>latest</code> (atau /cancel).")
        return

    data = await state.get_data()
    site = str(data.get("booru_site") or "safebooru")
    count = booru_service.clamp_count(int(data.get("booru_count") or 5))
    await state.clear()

    status_msg = await message.answer(
        f"⏳ Mengambil <b>{count}</b> gambar dari <b>{escape_html(BOORU_SITES.get(site, site))}</b> "
        f"(tag: <code>{escape_html(tags)}</code>)..."
    )

    posts, err = await booru_service.fetch_posts(site=site, tags=tags, count=count)
    if err or not posts:
        await status_msg.edit_text(f"⚠️ Gagal mengambil gambar: {escape_html(err or 'Tidak ada hasil')}")
        return

    job_dir = storage_service.create_job_dir("booru")
    try:
        downloaded = await booru_service.download_posts(posts, job_dir)
        if not downloaded:
            await status_msg.edit_text("⚠️ Gambar ditemukan tetapi gagal diunduh dari server sumber.")
            return

        if len(downloaded) == 1:
            post, path = downloaded[0]
            caption = (
                f"🖼 <b>{escape_html(BOORU_SITES.get(post.site, post.site))}</b> #{post.post_id}\n"
                f"🏷 <code>{escape_html(post.tags[:120])}</code>\n"
                f"🔗 <a href=\"{escape_html(post.source_page)}\">Sumber</a>"
            )
            await message.answer_photo(FSInputFile(path), caption=caption)
        else:
            media_builder = MediaGroupBuilder(
                caption=(
                    f"🖼 <b>{escape_html(BOORU_SITES.get(site, site))}</b> "
                    f"({len(downloaded)}/{count} gambar) • Tag: <code>{escape_html(tags)}</code>"
                )
            )
            for _, path in downloaded:
                media_builder.add_photo(media=FSInputFile(path))
            try:
                await message.answer_media_group(media=media_builder.build())
            except Exception:
                for post, path in downloaded:
                    try:
                        await message.answer_photo(
                            FSInputFile(path),
                            caption=f"🖼 {BOORU_SITES.get(post.site, post.site)} #{post.post_id}",
                        )
                    except Exception:
                        continue

        await status_msg.delete()
    except Exception as exc:
        logger.error("Booru send failed: %s", exc)
        await status_msg.edit_text(f"⚠️ Terjadi kesalahan saat mengirim gambar: {escape_html(exc)}")
    finally:
        storage_service.remove_dir_safe(job_dir)
