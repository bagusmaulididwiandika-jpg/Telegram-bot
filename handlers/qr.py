from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import QRStates
from bot.utils import escape_html, extract_command_args
from services.qr_service import qr_service
from services.storage_service import storage_service

router = Router(name="qr")
router.message.filter(FeatureEnabledFilter("feature_qr"))
router.callback_query.filter(FeatureEnabledFilter("feature_qr"))


async def _send_qr(message: Message, payload: str) -> None:
    out_path, job_dir = await qr_service.generate_qr(payload)
    try:
        await message.answer_photo(
            FSInputFile(out_path),
            caption=f"<b>QR Code</b>\n<code>{escape_html(payload[:200])}</code>",
        )
    finally:
        storage_service.remove_dir_safe(job_dir)


@router.callback_query(F.data == "tool:qr")
async def cb_tool_qr(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(QRStates.waiting_for_text)
    if callback.message:
        await callback.message.edit_text(
            "<b>QR Code Generator</b>\nSend any text or URL to encode into a QR code (or use <code>/qr &lt;text&gt;</code>):",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("qr"))
async def cmd_qr(message: Message, state: FSMContext) -> None:
    text = extract_command_args(message.text)
    if not text and message.reply_to_message and message.reply_to_message.text:
        text = message.reply_to_message.text
    if not text:
        await state.set_state(QRStates.waiting_for_text)
        await message.answer("Send text or a URL to generate a QR code (or /cancel):")
        return
    await _send_qr(message, text[:1000])


@router.message(QRStates.waiting_for_text)
async def state_qr_text(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.clear()
    await _send_qr(message, message.text.strip()[:1000])
