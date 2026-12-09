from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.keyboards import tools_menu_keyboard
from bot.utils import safe_edit_or_send

router = Router(name="tools")


@router.message(Command("tools"))
async def cmd_tools(message: Message) -> None:
    await message.answer(
        "🛠 <b>Tools Utilitas</b>\nPilih alat di bawah untuk melihat cara pakai atau memulai:",
        reply_markup=tools_menu_keyboard(),
    )


@router.callback_query(F.data == "menu:tools")
async def cb_menu_tools(callback: CallbackQuery) -> None:
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🛠 <b>Tools Utilitas</b>\nPilih alat di bawah:",
            reply_markup=tools_menu_keyboard(),
        )
    await callback.answer()
