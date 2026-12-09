from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from bot.database import db
from bot.keyboards import (
    back_to_menu_keyboard,
    main_menu_keyboard,
    profile_menu_keyboard,
)
from bot.permissions import is_bot_admin
from bot.states import ProfileStates
from bot.utils import escape_html, extract_command_args, safe_edit_or_send, validate_timezone
from config import settings
from services.ai_service import ai_service

router = Router(name="start")

START_BANNER_PATH = settings.base_dir / "assets" / "start_banner.jpg"


def _format_welcome(name: str) -> str:
    ai_status = f"Aktif ({ai_service.active_provider})" if ai_service.is_available else "Nonaktif (tanpa API key)"
    return (
        "👁‍🗨 <b>𝗦𝗨𝗣𝗘𝗥 𝗕𝗢𝗧 — ᴅᴀʀᴋ ɴᴇᴛᴡᴏʀᴋ</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🌑 <i>Selamat datang, <b>{escape_html(name)}</b>...</i>\n"
        "Asisten serba bisa dalam satu genggaman.\n\n"
        "⛓ <b>Fitur Tersedia:</b>\n"
        "🎬 <b>Downloader</b> — YT, TikTok (Video &amp; Slide), IG, FB, X\n"
        "🖤 <b>AI Assistant</b> — Chat, Ringkas, Rewrite, Jelasin Kode\n"
        "🌦 <b>Cuaca</b> — Prakiraan 24 jam &amp; 7 hari\n"
        "🕸 <b>Web Intel</b> — Search, Scrape, RSS &amp; Monitor Situs\n"
        "⏳ <b>Produktivitas</b> — Pengingat, Jadwal &amp; Catatan\n"
        "🛠 <b>Utilitas</b> — Translate, QR, Shortlink, Converter &amp; Teks\n"
        "🎮 <b>Komunitas</b> — Mini Games, Moderasi Grup &amp; Channel\n\n"
        f"⚡ <b>AI Engine:</b> <code>{escape_html(ai_status)}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🕯 <i>Pilih menu di bawah atau ketik /help</i>"
    )


async def _send_start_menu(message: Message, name: str, admin_flag: bool) -> None:
    caption = _format_welcome(name)
    markup = main_menu_keyboard(admin_flag)
    if START_BANNER_PATH.is_file():
        await message.answer_photo(
            FSInputFile(START_BANNER_PATH),
            caption=caption,
            reply_markup=markup,
        )
    else:
        await message.answer(caption, reply_markup=markup)


async def _format_profile_text(user_id: int) -> str:
    user = await db.users.get_by_id(user_id)
    if not user:
        return "⚠️ Profil tidak ditemukan."
    first_seen = user.first_seen.strftime("%Y-%m-%d %H:%M UTC") if user.first_seen else "N/A"
    last_active = user.last_active.strftime("%Y-%m-%d %H:%M UTC") if user.last_active else "N/A"
    username_str = f"@{escape_html(user.username)}" if user.username else "Tidak ada"
    ai_model = user.ai_model or f"Default ({ai_service.default_model()})"
    return (
        "⚙️ <b>Profil &amp; Pengaturan Kamu</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>User ID:</b> <code>{user.id}</code>\n"
        f"👤 <b>Nama:</b> {escape_html(user.first_name or '')} {escape_html(user.last_name or '')}\n"
        f"🔗 <b>Username:</b> {username_str}\n"
        f"🛡 <b>Peran:</b> {'Administrator' if user.is_admin else 'Pengguna Biasa'}\n"
        f"🌐 <b>Bahasa:</b> <code>{escape_html(user.language_code)}</code>\n"
        f"🕒 <b>Zona Waktu:</b> <code>{escape_html(user.timezone)}</code>\n"
        f"🧠 <b>Model AI:</b> <code>{escape_html(ai_model)}</code>\n"
        f"⌨️ <b>Perintah Dipakai:</b> <code>{user.commands_count}</code>\n"
        f"📥 <b>Total Download:</b> <code>{user.downloads_count}</code>\n"
        f"🕯 <b>Pertama Terlihat:</b> <code>{first_seen}</code>\n"
        f"⚡ <b>Terakhir Aktif:</b> <code>{last_active}</code>"
    )


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    name = user.first_name if user else "User"
    admin_flag = is_bot_admin(user.id if user else None)
    await _send_start_menu(message, name, admin_flag)


@router.message(Command("menu", "cancel"))
async def cmd_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    user = message.from_user
    name = user.first_name if user else "User"
    admin_flag = is_bot_admin(user.id if user else None)
    await _send_start_menu(message, name, admin_flag)


@router.message(Command("profile", "me", "settings"))
async def cmd_profile(message: Message) -> None:
    if not message.from_user:
        return
    text = await _format_profile_text(message.from_user.id)
    await message.answer(text, reply_markup=profile_menu_keyboard())


@router.message(Command("settimezone"))
async def cmd_set_timezone(message: Message) -> None:
    if not message.from_user:
        return
    arg = extract_command_args(message.text)
    if not arg:
        await message.answer(
            "🕒 Penggunaan: <code>/settimezone Asia/Jakarta</code> atau <code>/settimezone Asia/Makassar</code>"
        )
        return
    valid = validate_timezone(arg)
    if not valid:
        await message.answer(
            "⚠️ Zona waktu tidak dikenal. Gunakan format IANA seperti <code>Asia/Jakarta</code>, <code>UTC</code>, atau <code>Asia/Tokyo</code>."
        )
        return
    await db.users.set_timezone(message.from_user.id, valid)
    await message.answer(f"✅ Zona waktu diubah ke <code>{escape_html(valid)}</code>.")


@router.message(Command("setlang"))
async def cmd_set_language(message: Message) -> None:
    if not message.from_user:
        return
    arg = extract_command_args(message.text).lower()
    if not arg or len(arg) > 10:
        await message.answer("🌐 Penggunaan: <code>/setlang id</code> (kode ISO seperti id, en, ja, es, fr)")
        return
    await db.users.set_language(message.from_user.id, arg)
    await message.answer(f"✅ Bahasa pilihan diatur ke <code>{escape_html(arg)}</code>.")


@router.callback_query(F.data == "menu:home")
async def cb_menu_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    user = callback.from_user
    name = user.first_name or "User"
    admin_flag = is_bot_admin(user.id)
    if callback.message:
        if callback.message.photo:
            await callback.message.edit_caption(
                caption=_format_welcome(name),
                reply_markup=main_menu_keyboard(admin_flag),
            )
        else:
            try:
                await callback.message.delete()
            except Exception:
                pass
            await _send_start_menu(callback.message, name, admin_flag)
    await callback.answer()


@router.callback_query(F.data == "menu:profile")
async def cb_menu_profile(callback: CallbackQuery) -> None:
    if callback.message:
        text = await _format_profile_text(callback.from_user.id)
        await safe_edit_or_send(callback.message, text, reply_markup=profile_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data == "profile:timezone")
async def cb_profile_tz(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ProfileStates.waiting_for_timezone)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🕒 Kirim zona waktu IANA pilihanmu (contoh: <code>Asia/Jakarta</code>, <code>Asia/Makassar</code>, <code>UTC</code>):",
            reply_markup=back_to_menu_keyboard("menu:profile"),
        )
    await callback.answer()


@router.message(ProfileStates.waiting_for_timezone)
async def state_set_timezone(message: Message, state: FSMContext) -> None:
    if not message.from_user or not message.text:
        return
    valid = validate_timezone(message.text)
    if not valid:
        await message.answer("⚠️ Nama zona waktu tidak valid. Coba <code>Asia/Jakarta</code> atau <code>UTC</code>.")
        return
    await db.users.set_timezone(message.from_user.id, valid)
    await state.clear()
    await message.answer(
        f"✅ Zona waktu diperbarui ke <code>{escape_html(valid)}</code>.",
        reply_markup=profile_menu_keyboard(),
    )


@router.callback_query(F.data == "profile:language")
async def cb_profile_lang(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ProfileStates.waiting_for_language)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🌐 Kirim kode bahasa pilihanmu (contoh: <code>id</code>, <code>en</code>, <code>ja</code>):",
            reply_markup=back_to_menu_keyboard("menu:profile"),
        )
    await callback.answer()


@router.message(ProfileStates.waiting_for_language)
async def state_set_language(message: Message, state: FSMContext) -> None:
    if not message.from_user or not message.text:
        return
    lang = message.text.strip().lower()[:10]
    await db.users.set_language(message.from_user.id, lang)
    await state.clear()
    await message.answer(
        f"✅ Bahasa diperbarui ke <code>{escape_html(lang)}</code>.",
        reply_markup=profile_menu_keyboard(),
    )


@router.callback_query(F.data == "profile:ai_model")
async def cb_profile_ai_model(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ProfileStates.waiting_for_ai_model)
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            f"🧠 Model default saat ini: <code>{escape_html(ai_service.default_model())}</code>\n"
            "Kirim nama model kustom (contoh: <code>gemini-4-hydrogen</code> atau <code>gpt-4o-mini</code>), "
            "atau ketik <code>default</code> untuk reset:",
            reply_markup=back_to_menu_keyboard("menu:profile"),
        )
    await callback.answer()


@router.message(ProfileStates.waiting_for_ai_model)
async def state_set_ai_model(message: Message, state: FSMContext) -> None:
    if not message.from_user or not message.text:
        return
    val = message.text.strip()
    model_val = None if val.lower() == "default" else val[:100]
    await db.users.set_ai_model(message.from_user.id, model_val)
    await state.clear()
    label = model_val or f"Default ({settings.gemini_model})"
    await message.answer(
        f"✅ Preferensi model AI diatur ke <code>{escape_html(label)}</code>.",
        reply_markup=profile_menu_keyboard(),
    )


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()
