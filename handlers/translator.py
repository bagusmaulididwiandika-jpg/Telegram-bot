from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import TranslatorStates
from bot.utils import escape_html, extract_command_args
from services.translation_service import translation_service

router = Router(name="translator")
router.message.filter(FeatureEnabledFilter("feature_translator"))
router.callback_query.filter(FeatureEnabledFilter("feature_translator"))


@router.callback_query(F.data == "tool:translator")
async def cb_tool_translator(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(TranslatorStates.waiting_for_text)
    if callback.message:
        await callback.message.edit_text(
            "<b>Translator</b>\n\n"
            "Send <code>&lt;target_lang&gt; &lt;text&gt;</code> (e.g., <code>es Good morning, friend!</code>) "
            "or use <code>/tr es Hello world</code>.",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("tr", "translate"))
async def cmd_translate(message: Message) -> None:
    if not message.from_user:
        return
    raw = extract_command_args(message.text)
    if not raw and message.reply_to_message and message.reply_to_message.text:
        user = await db.users.get_by_id(message.from_user.id)
        target = user.language_code if user else "en"
        text = message.reply_to_message.text
    elif " " in raw:
        target, text = raw.split(maxsplit=1)
    else:
        await message.answer("Usage: <code>/tr &lt;lang_code&gt; &lt;text&gt;</code> (e.g. <code>/tr fr How are you?</code>)")
        return

    translated, err = await translation_service.translate(
        text=text, target_lang=target, user_id=message.from_user.id
    )
    if not translated:
        await message.answer(escape_html(err))
        return
    await message.answer(
        f"<b>Translation ({escape_html(target)})</b>\n\n{escape_html(translated)}"
    )


@router.message(TranslatorStates.waiting_for_text)
async def state_translate_text(message: Message, state: FSMContext) -> None:
    if not message.text or not message.from_user:
        return
    raw = message.text.strip()
    if " " not in raw:
        await message.answer("Format: <code>es Hello world</code> (language code followed by text).")
        return
    target, text = raw.split(maxsplit=1)
    await state.clear()
    translated, err = await translation_service.translate(
        text=text, target_lang=target, user_id=message.from_user.id
    )
    await message.answer(
        f"<b>Translation ({escape_html(target)})</b>\n\n{escape_html(translated)}"
        if translated
        else escape_html(err),
        reply_markup=back_to_menu_keyboard("menu:tools"),
    )
