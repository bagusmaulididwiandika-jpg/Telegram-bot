from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import ScraperStates
from bot.utils import escape_html, extract_command_args, extract_first_url, safe_edit_or_send, split_message
from services.scraper_service import scraper_service

router = Router(name="scraper")
router.message.filter(FeatureEnabledFilter("feature_scraper"))
router.callback_query.filter(FeatureEnabledFilter("feature_scraper"))


def _web_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="Scrape URL", callback_data="web:scrape")
    builder.button(text="Web Search", callback_data="web:search")
    builder.button(text="RSS Feeds", callback_data="tool:rss")
    builder.button(text="Site Monitor", callback_data="tool:monitor")
    builder.button(text="Back to Menu", callback_data="menu:home")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


@router.callback_query(F.data == "menu:web")
async def cb_menu_web(callback: CallbackQuery) -> None:
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🕸 <b>Web Intelligence &amp; Search</b>\n\n"
            "• <code>/scrape &lt;url&gt;</code> — Metadata, Open Graph &amp; cuplikan konten\n"
            "• <code>/og &lt;url&gt;</code> — Tag Open Graph\n"
            "• <code>/status &lt;url&gt;</code> — Cek status HTTP &amp; latensi\n"
            "• <code>/extract &lt;url&gt;</code> — Ekstrak teks halaman\n"
            "• <code>/search &lt;query&gt;</code> — Cari di web\n"
            "• <code>/rss_add &lt;url&gt;</code> — Langganan RSS feed\n"
            "• <code>/monitor_add &lt;url&gt;</code> — Pantau uptime &amp; perubahan situs",
            reply_markup=_web_menu_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data == "web:scrape")
async def cb_web_scrape(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ScraperStates.waiting_for_url)
    if callback.message:
        await callback.message.edit_text(
            "Send a public <code>http://</code> or <code>https://</code> URL to inspect:",
            reply_markup=back_to_menu_keyboard("menu:web"),
        )
    await callback.answer()


@router.message(ScraperStates.waiting_for_url)
async def state_scrape_url(message: Message, state: FSMContext) -> None:
    url = extract_first_url(message.text)
    if not url:
        await message.answer("Please send a valid http:// or https:// URL (or /cancel).")
        return
    await state.clear()
    await _send_scrape_summary(message, url)


async def _send_scrape_summary(message: Message, url: str) -> None:
    status = await message.answer("Fetching URL...")
    res, err = await scraper_service.scrape_url(url)
    if not res:
        await status.edit_text(escape_html(err))
        return

    og_lines = [f"  • <code>{escape_html(k)}</code>: {escape_html(v[:120])}" for k, v in list(res.og_data.items())[:8]]
    og_block = "\n".join(og_lines) if og_lines else "  • None detected"
    text = (
        f"<b>Web Scrape Summary</b>\n\n"
        f"• <b>Final URL:</b> {escape_html(res.final_url)}\n"
        f"• <b>HTTP Status:</b> <code>{res.status_code}</code> ({res.elapsed_ms} ms)\n"
        f"• <b>Content-Type:</b> <code>{escape_html(res.content_type)}</code>\n"
        f"• <b>Title:</b> {escape_html(res.title)}\n"
        f"• <b>Description:</b> {escape_html(res.description or 'N/A')}\n"
        f"• <b>Links Found:</b> <code>{res.links_count}</code>\n\n"
        f"<b>Open Graph / Meta Tags:</b>\n{og_block}\n\n"
        f"<b>Content Excerpt:</b>\n{escape_html(res.text_excerpt[:600])}"
    )
    await status.edit_text(text, disable_web_page_preview=True)


@router.message(Command("scrape", "urlinfo"))
async def cmd_scrape(message: Message) -> None:
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/scrape https://example.com</code>")
        return
    await _send_scrape_summary(message, url)


@router.message(Command("og"))
async def cmd_og(message: Message) -> None:
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/og https://example.com</code>")
        return
    res, err = await scraper_service.scrape_url(url)
    if not res:
        await message.answer(escape_html(err))
        return
    if not res.og_data:
        await message.answer("No Open Graph or Twitter meta tags found on that page.")
        return
    lines = [f"<b>Open Graph Tags — {escape_html(res.title)}</b>\n"]
    for k, v in list(res.og_data.items())[:20]:
        lines.append(f"• <code>{escape_html(k)}</code>: {escape_html(v[:220])}")
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/status https://example.com</code>")
        return
    resp, elapsed_ms, err = await scraper_service.fetch_safe(url)
    if not resp:
        await message.answer(f"<b>Check Failed:</b> {escape_html(err)}")
        return
    await message.answer(
        f"<b>HTTP Status Check</b>\n\n"
        f"• <b>URL:</b> {escape_html(str(resp.url))}\n"
        f"• <b>Status Code:</b> <code>{resp.status_code}</code>\n"
        f"• <b>Response Time:</b> <code>{elapsed_ms} ms</code>\n"
        f"• <b>Server:</b> <code>{escape_html(resp.headers.get('server', 'Unknown'))}</code>",
        disable_web_page_preview=True,
    )


@router.message(Command("extract"))
async def cmd_extract(message: Message) -> None:
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/extract https://example.com</code>")
        return
    res, err = await scraper_service.scrape_url(url)
    if not res:
        await message.answer(escape_html(err))
        return
    header = f"<b>Extracted Content — {escape_html(res.title)}</b>\n\n"
    for chunk in split_message(header + escape_html(res.text_excerpt)):
        await message.answer(chunk, disable_web_page_preview=True)
