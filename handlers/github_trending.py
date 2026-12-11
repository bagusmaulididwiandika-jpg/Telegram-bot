from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.utils import escape_html, extract_command_args, safe_edit_or_send
from services.github_service import github_service

router = Router(name="github_trending")
router.message.filter(FeatureEnabledFilter("feature_github_trending"))
router.callback_query.filter(FeatureEnabledFilter("feature_github_trending"))

POPULAR_LANGUAGES: list[tuple[str, str]] = [
    ("Semua Bahasa", ""),
    ("Python", "python"),
    ("TypeScript", "typescript"),
    ("JavaScript", "javascript"),
    ("Go", "go"),
    ("Rust", "rust"),
]


def _github_menu_keyboard(is_active: bool, current_lang: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="🔔 Notifikasi Harian: ON" if is_active else "🔕 Notifikasi Harian: OFF",
        callback_data="gh:toggle",
    )
    builder.button(text="🔥 Cek Trending Hari Ini", callback_data="gh:preview")
    for label, code in POPULAR_LANGUAGES:
        prefix = "✅ " if current_lang == code else ""
        builder.button(text=f"{prefix}{label}", callback_data=f"gh:lang:{code or 'all'}")
    builder.button(text="⬅️ Kembali ke Menu", callback_data="menu:home")
    builder.adjust(1, 1, 2, 2, 2, 1)
    return builder.as_markup()


async def _render_status_text(user_id: int) -> tuple[str, bool, str]:
    sub = await db.github.get_by_user(user_id)
    is_active = bool(sub and sub.is_active)
    lang = sub.language if sub else ""
    lang_display = lang.title() if lang else "Semua Bahasa"
    last_sent = sub.last_sent_date if (sub and sub.last_sent_date) else "Belum pernah"
    text = (
        "🐙 <b>GitHub Daily Trending Notification</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"• <b>Status Notifikasi:</b> <code>{'AKTIF' if is_active else 'NONAKTIF'}</code>\n"
        f"• <b>Filter Bahasa:</b> <code>{escape_html(lang_display)}</code>\n"
        f"• <b>Jadwal Kirim:</b> <code>Setiap hari pukul 08:00 WIB</code>\n"
        f"• <b>Terakhir Dikirim:</b> <code>{escape_html(last_sent)}</code>\n\n"
        "<i>Nyalakan notifikasi untuk menerima daftar repo GitHub trending harian secara otomatis.</i>"
    )
    return text, is_active, lang


@router.message(Command("github", "trending"))
async def cmd_github(message: Message) -> None:
    if not message.from_user:
        return
    arg = extract_command_args(message.text).strip().lower()
    if arg in {"on", "off"}:
        active = arg == "on"
        await db.github.set_subscription(message.from_user.id, message.chat.id, active)
    elif arg == "now":
        sub = await db.github.get_by_user(message.from_user.id)
        lang = sub.language if sub else ""
        repos, err = await github_service.fetch_daily_trending(language=lang, limit=8)
        if err or not repos:
            await message.answer(f"⚠️ Gagal mengambil trending GitHub: {escape_html(err or 'Kosong')}")
            return
        await message.answer(
            github_service.format_digest(repos, language=lang),
            disable_web_page_preview=True,
        )
        return

    text, is_active, lang = await _render_status_text(message.from_user.id)
    await message.answer(text, reply_markup=_github_menu_keyboard(is_active, lang))


@router.callback_query(F.data == "tool:github")
async def cb_github_menu(callback: CallbackQuery) -> None:
    if not callback.from_user:
        return
    text, is_active, lang = await _render_status_text(callback.from_user.id)
    if callback.message:
        await safe_edit_or_send(callback.message, text, reply_markup=_github_menu_keyboard(is_active, lang))
    await callback.answer()


@router.callback_query(F.data == "gh:toggle")
async def cb_github_toggle(callback: CallbackQuery) -> None:
    if not callback.from_user or not callback.message:
        return
    sub = await db.github.toggle(callback.from_user.id, callback.message.chat.id)
    text, is_active, lang = await _render_status_text(callback.from_user.id)
    await safe_edit_or_send(callback.message, text, reply_markup=_github_menu_keyboard(is_active, lang))
    await callback.answer(f"Notifikasi GitHub {'AKTIF' if sub.is_active else 'NONAKTIF'}")


@router.callback_query(F.data.startswith("gh:lang:"))
async def cb_github_language(callback: CallbackQuery) -> None:
    if not callback.from_user or not callback.message:
        return
    raw_lang = (callback.data or "").split("gh:lang:", 1)[-1]
    lang_code = "" if raw_lang == "all" else raw_lang
    await db.github.set_language(callback.from_user.id, callback.message.chat.id, lang_code)
    text, is_active, lang = await _render_status_text(callback.from_user.id)
    await safe_edit_or_send(callback.message, text, reply_markup=_github_menu_keyboard(is_active, lang))
    await callback.answer(f"Filter bahasa: {lang_code.title() if lang_code else 'Semua Bahasa'}")


@router.callback_query(F.data == "gh:preview")
async def cb_github_preview(callback: CallbackQuery) -> None:
    if not callback.from_user or not callback.message:
        return
    await callback.answer("Mengambil GitHub trending hari ini...")
    sub = await db.github.get_by_user(callback.from_user.id)
    lang = sub.language if sub else ""
    repos, err = await github_service.fetch_daily_trending(language=lang, limit=8)
    if err or not repos:
        await callback.message.answer(f"⚠️ Gagal mengambil trending GitHub: {escape_html(err or 'Kosong')}")
        return
    await callback.message.answer(
        github_service.format_digest(repos, language=lang),
        disable_web_page_preview=True,
    )
