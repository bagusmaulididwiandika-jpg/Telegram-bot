from __future__ import annotations

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import AIStates
from bot.utils import escape_html, extract_command_args, safe_edit_or_send, split_message
from services.ai_service import ai_service

router = Router(name="ai")
router.message.filter(FeatureEnabledFilter("feature_ai"))
router.callback_query.filter(FeatureEnabledFilter("feature_ai"))


def _ai_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Start AI Chat", callback_data="ai:chat")
    builder.button(text="Summarize Text", callback_data="ai:summarize")
    builder.button(text="Rewrite Text", callback_data="ai:rewrite")
    builder.button(text="Explain Code", callback_data="ai:explain")
    builder.button(text="Clear History", callback_data="ai:clear")
    builder.button(text="Main Menu", callback_data="menu:home")
    builder.adjust(2, 2, 2)
    return builder.as_markup()


async def _get_user_model(user_id: int) -> str | None:
    u = await db.users.get_by_id(user_id)
    return u.ai_model if u else None


async def _ensure_ai_available(message: Message) -> bool:
    if not ai_service.is_available:
        await message.answer(
            "AI Assistant is currently disabled because no <code>GEMINI_API_KEY</code> or "
            "<code>OPENAI_API_KEY</code> is configured."
        )
        return False
    return True


async def _send_ai_answer(message: Message, text: str) -> None:
    for chunk in split_message(escape_html(text)):
        await message.answer(chunk)


@router.callback_query(F.data == "menu:ai")
async def cb_menu_ai(callback: CallbackQuery) -> None:
    status = f"Aktif ({ai_service.active_provider} / {ai_service.default_model()})" if ai_service.is_available else "Nonaktif (API key kosong)"
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🖤 <b>AI Assistant</b>\n\n"
            f"• ⚡ <b>Status:</b> <code>{escape_html(status)}</code>\n"
            "• <code>/ai &lt;prompt&gt;</code> — Tanya dengan memori konteks\n"
            "• <code>/chat</code> — Mode chat AI berkelanjutan\n"
            "• <code>/summarize &lt;teks&gt;</code> — Ringkasan poin penting\n"
            "• <code>/rewrite &lt;teks&gt;</code> — Rapikan &amp; tulis ulang\n"
            "• <code>/explain &lt;kode&gt;</code> — Penjelasan kode\n"
            "• <code>/generate &lt;prompt&gt;</code> — Content generation\n"
            "• <code>/clear_ai</code> — Clear conversation history",
            reply_markup=_ai_menu_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data == "ai:chat")
async def cb_ai_chat(callback: CallbackQuery, state: FSMContext) -> None:
    if not ai_service.is_available:
        await callback.answer("AI is disabled (no API credentials configured).", show_alert=True)
        return
    await state.set_state(AIStates.chatting)
    if callback.message:
        await callback.message.edit_text(
            "<b>AI Chat Mode Active</b>\nSend any message to chat with persistent context. Use /cancel or /clear_ai anytime.",
            reply_markup=back_to_menu_keyboard("menu:ai"),
        )
    await callback.answer()


@router.callback_query(F.data == "ai:summarize")
async def cb_ai_summarize(callback: CallbackQuery, state: FSMContext) -> None:
    if not ai_service.is_available:
        await callback.answer("AI is disabled (no API credentials configured).", show_alert=True)
        return
    await state.set_state(AIStates.waiting_for_summarize)
    if callback.message:
        await callback.message.edit_text("Send the text you want summarized:", reply_markup=back_to_menu_keyboard("menu:ai"))
    await callback.answer()


@router.callback_query(F.data == "ai:rewrite")
async def cb_ai_rewrite(callback: CallbackQuery, state: FSMContext) -> None:
    if not ai_service.is_available:
        await callback.answer("AI is disabled (no API credentials configured).", show_alert=True)
        return
    await state.set_state(AIStates.waiting_for_rewrite)
    if callback.message:
        await callback.message.edit_text("Send the text you want rewritten:", reply_markup=back_to_menu_keyboard("menu:ai"))
    await callback.answer()


@router.callback_query(F.data == "ai:explain")
async def cb_ai_explain(callback: CallbackQuery, state: FSMContext) -> None:
    if not ai_service.is_available:
        await callback.answer("AI is disabled (no API credentials configured).", show_alert=True)
        return
    await state.set_state(AIStates.waiting_for_explain)
    if callback.message:
        await callback.message.edit_text("Paste the code snippet you want explained:", reply_markup=back_to_menu_keyboard("menu:ai"))
    await callback.answer()


@router.callback_query(F.data == "ai:clear")
async def cb_ai_clear(callback: CallbackQuery) -> None:
    removed = await db.ai.clear_history(callback.from_user.id)
    await callback.answer(f"Cleared {removed} saved message(s).", show_alert=True)


@router.message(Command("clear_ai", "clearhistory"))
async def cmd_clear_ai(message: Message) -> None:
    if not message.from_user:
        return
    removed = await db.ai.clear_history(message.from_user.id)
    await message.answer(f"Cleared {removed} message(s) from your AI conversation history.")


@router.message(Command("chat"))
async def cmd_chat_mode(message: Message, state: FSMContext) -> None:
    if not await _ensure_ai_available(message):
        return
    await state.set_state(AIStates.chatting)
    await message.answer(
        "AI chat mode enabled. Send messages directly; use /clear_ai to reset memory or /cancel to exit."
    )


@router.message(Command("ai", "ask", "generate"))
async def cmd_ai(message: Message) -> None:
    if not message.from_user or not await _ensure_ai_available(message):
        return
    prompt = extract_command_args(message.text)
    if not prompt and message.reply_to_message and message.reply_to_message.text:
        prompt = message.reply_to_message.text
    if not prompt:
        await message.answer("Usage: <code>/ai &lt;your question or prompt&gt;</code>")
        return
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    user_model = await _get_user_model(message.from_user.id)
    reply, err = await ai_service.generate_reply(
        user_id=message.from_user.id,
        prompt=prompt,
        use_history=True,
        user_model=user_model,
    )
    if not reply:
        await message.answer(escape_html(err))
        return
    await _send_ai_answer(message, reply)


@router.message(Command("summarize"))
async def cmd_summarize(message: Message) -> None:
    if not message.from_user or not await _ensure_ai_available(message):
        return
    text = extract_command_args(message.text)
    if not text and message.reply_to_message and message.reply_to_message.text:
        text = message.reply_to_message.text
    if not text:
        await message.answer("Usage: <code>/summarize &lt;text&gt;</code> or reply to a message.")
        return
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply, err = await ai_service.summarize(
        message.from_user.id, text, await _get_user_model(message.from_user.id)
    )
    await _send_ai_answer(message, reply or err)


@router.message(Command("rewrite"))
async def cmd_rewrite(message: Message) -> None:
    if not message.from_user or not await _ensure_ai_available(message):
        return
    text = extract_command_args(message.text)
    if not text and message.reply_to_message and message.reply_to_message.text:
        text = message.reply_to_message.text
    if not text:
        await message.answer("Usage: <code>/rewrite &lt;text&gt;</code> or reply to a message.")
        return
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply, err = await ai_service.rewrite(
        message.from_user.id, text, user_model=await _get_user_model(message.from_user.id)
    )
    await _send_ai_answer(message, reply or err)


@router.message(Command("explain"))
async def cmd_explain(message: Message) -> None:
    if not message.from_user or not await _ensure_ai_available(message):
        return
    code = extract_command_args(message.text)
    if not code and message.reply_to_message and message.reply_to_message.text:
        code = message.reply_to_message.text
    if not code:
        await message.answer("Usage: <code>/explain &lt;code&gt;</code> or reply to a code message.")
        return
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply, err = await ai_service.explain_code(
        message.from_user.id, code, await _get_user_model(message.from_user.id)
    )
    await _send_ai_answer(message, reply or err)


@router.message(AIStates.chatting)
async def state_ai_chat(message: Message) -> None:
    if not message.from_user or not message.text:
        return
    if not await _ensure_ai_available(message):
        return
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply, err = await ai_service.generate_reply(
        user_id=message.from_user.id,
        prompt=message.text,
        use_history=True,
        user_model=await _get_user_model(message.from_user.id),
    )
    await _send_ai_answer(message, reply or err)


@router.message(AIStates.waiting_for_summarize)
async def state_ai_summarize(message: Message, state: FSMContext) -> None:
    if not message.from_user or not message.text:
        return
    await state.clear()
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply, err = await ai_service.summarize(
        message.from_user.id, message.text, await _get_user_model(message.from_user.id)
    )
    await _send_ai_answer(message, reply or err)


@router.message(AIStates.waiting_for_rewrite)
async def state_ai_rewrite(message: Message, state: FSMContext) -> None:
    if not message.from_user or not message.text:
        return
    await state.clear()
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply, err = await ai_service.rewrite(
        message.from_user.id, message.text, user_model=await _get_user_model(message.from_user.id)
    )
    await _send_ai_answer(message, reply or err)


@router.message(AIStates.waiting_for_explain)
async def state_ai_explain(message: Message, state: FSMContext) -> None:
    if not message.from_user or not message.text:
        return
    await state.clear()
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply, err = await ai_service.explain_code(
        message.from_user.id, message.text, await _get_user_model(message.from_user.id)
    )
    await _send_ai_answer(message, reply or err)
