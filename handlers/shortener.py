from __future__ import annotations

import secrets
import string

import httpx
from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import ShortenerStates
from bot.utils import escape_html, extract_command_args, extract_first_url, validate_public_url
from config import settings

router = Router(name="shortener")
router.message.filter(FeatureEnabledFilter("feature_shortener"))
router.callback_query.filter(FeatureEnabledFilter("feature_shortener"))


def _generate_code(length: int = 7) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


async def _shorten_url(user_id: int, url: str) -> tuple[str | None, str]:
    ok, err = await validate_public_url(url)
    if not ok:
        return None, err

    # Optional external shortener API
    if settings.shortener_api_url.strip():
        try:
            headers = {}
            if settings.shortener_api_key.strip():
                headers["Authorization"] = f"Bearer {settings.shortener_api_key.strip()}"
            async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
                resp = await client.post(
                    settings.shortener_api_url.strip(),
                    json={"url": url},
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
                short = data.get("short_url") or data.get("link") or data.get("url")
                if short:
                    return str(short), ""
        except Exception:
            pass

    # Built-in persistent slug registry
    for _ in range(5):
        code = _generate_code()
        existing = await db.short_urls.get_by_code(code)
        if existing is None:
            item = await db.short_urls.create(user_id=user_id, code=code, original_url=url)
            base = settings.public_base_url.strip().rstrip("/")
            if base:
                return f"{base}/{item.code}", ""
            return f"code:{item.code}", ""
    return None, "Could not generate a unique short code."


@router.callback_query(F.data == "tool:shortener")
async def cb_tool_shortener(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ShortenerStates.waiting_for_url)
    if callback.message:
        await callback.message.edit_text(
            "<b>URL Shortener</b>\n\n"
            "Send a public URL to shorten, or use:\n"
            "• <code>/shorten https://example.com</code>\n"
            "• <code>/expand &lt;code&gt;</code>\n"
            "• <code>/myurls</code>",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("shorten"))
async def cmd_shorten(message: Message) -> None:
    if not message.from_user:
        return
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/shorten https://example.com/very/long/path</code>")
        return
    short, err = await _shorten_url(message.from_user.id, url)
    if not short:
        await message.answer(escape_html(err))
        return
    if short.startswith("code:"):
        code = short.split(":", 1)[1]
        await message.answer(
            f"<b>Short Link Saved</b>\n"
            f"• <b>Code:</b> <code>{escape_html(code)}</code>\n"
            f"• <b>Target:</b> {escape_html(url)}\n"
            f"Resolve anytime with <code>/expand {escape_html(code)}</code>.",
            disable_web_page_preview=True,
        )
    else:
        await message.answer(
            f"<b>Short URL:</b> {escape_html(short)}\n<b>Original:</b> {escape_html(url)}",
            disable_web_page_preview=True,
        )


@router.message(Command("expand"))
async def cmd_expand(message: Message) -> None:
    code = extract_command_args(message.text).replace("code:", "").strip()
    if not code:
        await message.answer("Usage: <code>/expand &lt;short_code&gt;</code>")
        return
    item = await db.short_urls.get_by_code(code)
    if not item:
        await message.answer("Short code not found.")
        return
    await db.short_urls.increment_clicks(code)
    await message.answer(
        f"<b>Expanded URL</b>\n• <b>Code:</b> <code>{escape_html(item.code)}</code>\n"
        f"• <b>Clicks:</b> <code>{item.clicks + 1}</code>\n"
        f"• <b>Target:</b> {escape_html(item.original_url)}",
        disable_web_page_preview=True,
    )


@router.message(Command("myurls"))
async def cmd_myurls(message: Message) -> None:
    if not message.from_user:
        return
    items = await db.short_urls.list_by_user(message.from_user.id)
    if not items:
        await message.answer("You have not shortened any URLs yet.")
        return
    lines = ["<b>Your Shortened URLs</b>\n"]
    for item in items:
        lines.append(
            f"• <code>{escape_html(item.code)}</code> ({item.clicks} clicks) -> {escape_html(item.original_url)}"
        )
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(ShortenerStates.waiting_for_url)
async def state_shorten_url(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return
    url = extract_first_url(message.text)
    if not url:
        await message.answer("Please send a valid http:// or https:// URL (or /cancel).")
        return
    await state.clear()
    short, err = await _shorten_url(message.from_user.id, url)
    if not short:
        await message.answer(escape_html(err))
        return
    await message.answer(
        f"<b>Shortened:</b> <code>{escape_html(short)}</code>\n<b>Target:</b> {escape_html(url)}",
        disable_web_page_preview=True,
        reply_markup=back_to_menu_keyboard("menu:tools"),
    )
