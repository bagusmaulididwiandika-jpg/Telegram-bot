from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import FSInputFile, Message

from bot.filters import AdminFilter
from bot.states import AdminStates
from bot.utils import escape_html
from services.storage_service import storage_service

router = Router(name="backup")
router.message.filter(AdminFilter())


@router.message(Command("backup"))
async def cmd_backup(message: Message) -> None:
    status = await message.answer("Creating database backup...")
    backup_path, info = await storage_service.create_backup()
    if not backup_path:
        await status.edit_text(escape_html(info))
        return
    await message.answer_document(
        FSInputFile(backup_path),
        caption="<b>Database Backup</b>\nKeep this file safe for disaster recovery.",
    )
    await status.delete()


@router.message(Command("restore"))
async def cmd_restore(message: Message, state: FSMContext) -> None:
    if message.reply_to_message and message.reply_to_message.document:
        doc = message.reply_to_message.document
        job_dir = storage_service.create_job_dir("restore")
        dest = job_dir / (doc.file_name or "restore.db")
        try:
            await message.bot.download(doc, destination=dest)
            ok, info = await storage_service.restore_backup(dest)
            await message.answer(f"{'Restored' if ok else 'Restore failed'}: {escape_html(info)}")
        finally:
            storage_service.remove_dir_safe(job_dir)
        return

    await state.set_state(AdminStates.waiting_for_restore_db)
    await message.answer("Please upload a SQLite <code>.db</code> backup file to restore (or /cancel).")
