from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.keyboards import back_to_menu_keyboard
from bot.permissions import is_bot_admin
from bot.utils import safe_edit_or_send

router = Router(name="help")

HELP_SECTIONS: dict[str, str] = {
    "overview": (
        "📖 <b>Super Bot — Daftar Perintah</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "🌑 <b>Inti:</b>\n"
        "• /start, /menu — Menu utama interaktif\n"
        "• /profile, /settings — Profil, zona waktu, bahasa &amp; statistik\n"
        "• /cancel — Batalkan proses input yang sedang berjalan\n\n"
        "🕯 Pilih kategori di bawah untuk melihat perintah lengkap."
    ),
    "media": (
        "🎬 <b>Media Downloader &amp; Cuaca</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• /dl &lt;url&gt; — Download video, audio, atau foto\n"
        "• /img &lt;url&gt; — Download gambar / TikTok slide / IG foto\n"
        "• /mp3 &lt;url&gt; — Ekstrak audio MP3\n"
        "• /mp4 &lt;url&gt; — Download video MP4\n"
        "• /yt, /tt, /ig, /fb &lt;url&gt; — Downloader khusus per platform\n"
        "• /mediainfo — Balas ke media untuk cek metadata\n"
        "• /weather &lt;kota&gt; — Cuaca saat ini, prakiraan 24 jam &amp; 7 hari"
    ),
    "ai_web": (
        "🖤 <b>AI &amp; Web Intelligence</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• /ai &lt;prompt&gt; — Chat dengan memori konteks\n"
        "• /chat — Masuk mode chat AI berkelanjutan\n"
        "• /clear_ai — Hapus riwayat percakapan AI\n"
        "• /summarize, /rewrite, /explain — Helper AI instan\n"
        "• /search &lt;query&gt; — Cari di web\n"
        "• /scrape &lt;url&gt;, /og &lt;url&gt;, /status &lt;url&gt; — Inspeksi web\n"
        "• /rss_add &lt;url&gt;, /rss_list, /rss_del &lt;id&gt; — RSS feeds\n"
        "• /monitor_add &lt;url&gt;, /monitor_list — Pantau uptime situs"
    ),
    "productivity": (
        "⏳ <b>Produktivitas &amp; Utilitas</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• /remind — Buat pengingat (sekali/harian/mingguan/bulanan/ultah)\n"
        "• /reminders — Kelola pengingat aktif\n"
        "• /schedule, /announce — Pesan terjadwal &amp; pengumuman\n"
        "• /note, /notes, /searchnotes — Catatan pribadi\n"
        "• /tr &lt;bahasa&gt; &lt;teks&gt; — Penerjemah bahasa\n"
        "• /calc &lt;ekspresi&gt;, /unit — Kalkulator &amp; konversi satuan\n"
        "• /qr &lt;teks&gt; — Generator QR code\n"
        "• /shorten &lt;url&gt;, /myurls — Pemendek URL\n"
        "• /convert, /pdftext, /txt2pdf — Konverter file\n"
        "• /texttools — Hitung kata, Base64, hash, format JSON, password"
    ),
    "community": (
        "🎮 <b>Grup, Channel &amp; Games</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "• /games, /trivia, /guess, /rps, /dice, /leaderboard\n"
        "• Grup: /rules, /setrules, /setwelcome, /antispam, /warn, /warns, /mute, /unmute, /kick, /banmember, /pin\n"
        "• Channel: /channelpost, /schedulepost, /channelformat\n"
        "• Admin: /admin, /stats, /broadcast, /ban, /unban, /maintenance, /logs, /backup, /restore"
    ),
}


def _help_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🎬 Media & Cuaca", callback_data="help:media")
    builder.button(text="🖤 AI & Web", callback_data="help:ai_web")
    builder.button(text="⏳ Produktivitas & Tools", callback_data="help:productivity")
    builder.button(text="🎮 Grup, Channel & Games", callback_data="help:community")
    builder.button(text="⬅️ Menu Utama", callback_data="menu:home")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_SECTIONS["overview"], reply_markup=_help_keyboard())


@router.callback_query(F.data == "menu:help")
async def cb_menu_help(callback: CallbackQuery) -> None:
    if callback.message:
        await safe_edit_or_send(callback.message, HELP_SECTIONS["overview"], reply_markup=_help_keyboard())
    await callback.answer()


@router.callback_query(F.data.startswith("help:"))
async def cb_help_section(callback: CallbackQuery) -> None:
    section = (callback.data or "").split(":", 1)[-1]
    text = HELP_SECTIONS.get(section, HELP_SECTIONS["overview"])
    if section == "community" and not is_bot_admin(callback.from_user.id):
        text += "\n\n<i>Catatan: Perintah admin hanya muncul untuk administrator bot.</i>"
    if callback.message:
        kb = _help_keyboard() if section != "overview" else back_to_menu_keyboard("menu:home")
        await safe_edit_or_send(callback.message, text, reply_markup=kb)
    await callback.answer()
