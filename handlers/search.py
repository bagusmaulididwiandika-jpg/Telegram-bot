from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import ScraperStates
from bot.utils import escape_html, extract_command_args
from services.search_service import search_service

router = Router(name="search")
router.message.filter(FeatureEnabledFilter("feature_search"))
router.callback_query.filter(FeatureEnabledFilter("feature_search"))

MAX_SEARCH_MESSAGE_LEN = 4000


def _search_result_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔁 Cari Lagi", callback_data="web:search")
    builder.button(text="🏠 Menu Utama", callback_data="menu:home")
    builder.adjust(2)
    return builder.as_markup()


def _format_search_results(query: str, results: list) -> str:
    header = f"🔎 <b>Hasil Pencarian: {escape_html(query)}</b>\n"
    blocks: list[str] = [header]
    total_len = len(header)

    for idx, item in enumerate(results, start=1):
        url = str(item.url or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        source = f" <i>· {escape_html(item.source)}</i>" if item.source else ""
        snippet = escape_html(item.snippet) if item.snippet else "<i>Tanpa ringkasan.</i>"
        entry = (
            f"{idx}. <b><a href=\"{escape_html(url)}\">{escape_html(item.title)}</a></b>{source}\n"
            f"   {snippet}"
        )
        # Keep well under Telegram's 4096-character limit.
        if total_len + len(entry) + 2 > MAX_SEARCH_MESSAGE_LEN:
            break
        blocks.append(entry)
        total_len += len(entry) + 2

    return "\n\n".join(blocks)


async def _run_search(message: Message, query: str) -> None:
    status = await message.answer(f"🔎 Mencari <i>{escape_html(query)}</i>...")
    results, err = await search_service.search(query, max_results=5)
    if err:
        await status.edit_text(
            f"⚠️ {escape_html(err[:500])}",
            reply_markup=_search_result_keyboard(),
            disable_web_page_preview=True,
        )
        return
    if not results:
        await status.edit_text(
            f"😕 Tidak ada hasil untuk <b>{escape_html(query)}</b>.\n"
            "Coba gunakan kata kunci yang lebih singkat atau spesifik.",
            reply_markup=_search_result_keyboard(),
            disable_web_page_preview=True,
        )
        return

    text = _format_search_results(query, results)
    await status.edit_text(
        text,
        reply_markup=_search_result_keyboard(),
        disable_web_page_preview=True,
    )


@router.message(Command("search", "web", "cari"))
async def cmd_search(message: Message, state: FSMContext) -> None:
    query = extract_command_args(message.text)
    if not query:
        await state.set_state(ScraperStates.waiting_for_search_query)
        await message.answer(
            "🕸 <b>Pencarian Web</b>\n\nKirim kata kunci atau gunakan "
            "<code>/search &lt;kata kunci&gt;</code>.\nContoh: <code>/search harga emas hari ini</code>",
            reply_markup=back_to_menu_keyboard("menu:web"),
        )
        return
    await state.clear()
    await _run_search(message, query)


@router.callback_query(F.data == "web:search")
async def cb_web_search(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ScraperStates.waiting_for_search_query)
    if callback.message:
        await callback.message.edit_text(
            "🕸 <b>Pencarian Web</b>\n\nKirim kata kunci yang ingin kamu cari:",
            reply_markup=back_to_menu_keyboard("menu:web"),
        )
    await callback.answer()


@router.message(ScraperStates.waiting_for_search_query)
async def state_search_query(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    text = message.text.strip()
    if text.startswith("/"):
        if text.lower().startswith("/cancel"):
            await state.clear()
            await message.answer("Pencarian dibatalkan.", reply_markup=back_to_menu_keyboard("menu:web"))
        else:
            await message.answer("Kirim kata kunci pencarian (atau ketik /cancel untuk batal).")
        return
    await state.clear()
    await _run_search(message, text)
