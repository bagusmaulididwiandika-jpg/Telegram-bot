from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def main_menu_keyboard(is_admin: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🎬 Media Downloader", callback_data="menu:downloader")
    builder.button(text="🖤 AI Assistant", callback_data="menu:ai")
    builder.button(text="🌦 Cuaca", callback_data="menu:weather")
    builder.button(text="🕸 Web & Search", callback_data="menu:web")
    builder.button(text="⏳ Pengingat & Jadwal", callback_data="menu:reminders")
    builder.button(text="🗒 Catatan", callback_data="menu:notes")
    builder.button(text="🛠 Tools Utilitas", callback_data="menu:tools")
    builder.button(text="🎮 Mini Games", callback_data="menu:games")
    builder.button(text="⚙️ Profil & Pengaturan", callback_data="menu:profile")
    builder.button(text="📖 Bantuan & Perintah", callback_data="menu:help")
    if is_admin:
        builder.button(text="👁‍🗨 Panel Admin", callback_data="admin:home")
    builder.adjust(2)
    return builder.as_markup()


def back_to_menu_keyboard(target: str = "menu:home") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Kembali ke Menu", callback_data=target)]]
    )


def tools_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🌐 Translator", callback_data="tool:translator")
    builder.button(text="🧮 Kalkulator", callback_data="tool:calculator")
    builder.button(text="🔳 QR Code", callback_data="tool:qr")
    builder.button(text="🔗 Shortener URL", callback_data="tool:shortener")
    builder.button(text="📂 Konverter File", callback_data="tool:converter")
    builder.button(text="✍️ Text Tools", callback_data="tool:text")
    builder.button(text="📡 RSS Feeds", callback_data="tool:rss")
    builder.button(text="👁 Monitor Situs", callback_data="tool:monitor")
    builder.button(text="🐙 GitHub Trending", callback_data="tool:github")
    builder.button(text="⬅️ Kembali ke Menu", callback_data="menu:home")
    builder.adjust(2, 2, 2, 2, 1, 1)
    return builder.as_markup()


def profile_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🕒 Atur Zona Waktu", callback_data="profile:timezone")
    builder.button(text="🌐 Atur Bahasa", callback_data="profile:language")
    builder.button(text="🧠 Atur Model AI", callback_data="profile:ai_model")
    builder.button(text="🔄 Segarkan Profil", callback_data="menu:profile")
    builder.button(text="⬅️ Kembali ke Menu", callback_data="menu:home")
    builder.adjust(2, 2, 1)
    return builder.as_markup()


def admin_home_keyboard(maintenance_on: bool) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="📊 Statistik", callback_data="admin:stats")
    builder.button(text="🩺 Kesehatan Sistem", callback_data="admin:health")
    builder.button(text="👥 Pengguna", callback_data="admin:users:0")
    builder.button(text="🎛 Toggle Fitur", callback_data="admin:features")
    builder.button(
        text=f"🚧 Maintenance: {'ON' if maintenance_on else 'OFF'}",
        callback_data="admin:toggle_maintenance",
    )
    builder.button(text="📢 Broadcast", callback_data="admin:broadcast")
    builder.button(text="📜 Log Error", callback_data="admin:logs")
    builder.button(text="💾 Backup DB", callback_data="admin:backup")
    builder.button(text="♻️ Restore DB", callback_data="admin:restore")
    builder.button(text="🖼 Booru Downloader (Exclusif)", callback_data="admin:booru")
    builder.button(text="🏠 Menu Utama", callback_data="menu:home")
    builder.adjust(2, 2, 2, 2, 1, 1)
    return builder.as_markup()


def pagination_keyboard(
    prefix: str, page: int, total_pages: int, back_callback: str = "menu:home"
) -> InlineKeyboardMarkup:
    row: list[InlineKeyboardButton] = []
    if page > 0:
        row.append(InlineKeyboardButton(text="◀️ Prev", callback_data=f"{prefix}:{page - 1}"))
    row.append(InlineKeyboardButton(text=f"{page + 1}/{max(1, total_pages)}", callback_data="noop"))
    if page + 1 < total_pages:
        row.append(InlineKeyboardButton(text="Next ▶️", callback_data=f"{prefix}:{page + 1}"))
    return InlineKeyboardMarkup(
        inline_keyboard=[row, [InlineKeyboardButton(text="⬅️ Kembali", callback_data=back_callback)]]
    )
