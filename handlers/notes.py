from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.states import NoteStates
from bot.utils import escape_html, extract_command_args, safe_edit_or_send

router = Router(name="notes")
router.message.filter(FeatureEnabledFilter("feature_notes"))
router.callback_query.filter(FeatureEnabledFilter("feature_notes"))


def _notes_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="New Note", callback_data="note:new")
    builder.button(text="View Notes", callback_data="note:list:0")
    builder.button(text="Search Notes", callback_data="note:search")
    builder.button(text="Main Menu", callback_data="menu:home")
    builder.adjust(2, 2)
    return builder.as_markup()


async def _render_notes_page(user_id: int, page: int = 0) -> tuple[str, InlineKeyboardMarkup]:
    page_size = 6
    notes, total = await db.notes.list_by_user(user_id, offset=page * page_size, limit=page_size)
    if not notes:
        return "You have no saved notes yet.", _notes_menu_keyboard()

    total_pages = max(1, (total + page_size - 1) // page_size)
    lines = [f"<b>Your Notes ({total}) — Page {page + 1}/{total_pages}</b>\n"]
    builder = InlineKeyboardBuilder()
    for n in notes:
        lines.append(f"• <b>#{n.id} {escape_html(n.title)}</b>\n  {escape_html(n.content[:80])}")
        builder.button(text=f"Open #{n.id}", callback_data=f"note:view:{n.id}")
        builder.button(text=f"Del #{n.id}", callback_data=f"note:del:{n.id}")
    if page > 0:
        builder.button(text="Prev", callback_data=f"note:list:{page - 1}")
    if page + 1 < total_pages:
        builder.button(text="Next", callback_data=f"note:list:{page + 1}")
    builder.button(text="New Note", callback_data="note:new")
    builder.button(text="Main Menu", callback_data="menu:home")
    builder.adjust(2)
    return "\n".join(lines), builder.as_markup()


@router.callback_query(F.data == "menu:notes")
async def cb_menu_notes(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await safe_edit_or_send(
            callback.message,
            "🗒 <b>Catatan Pribadi</b>\n\n"
            "• <code>/note Judul | Isi</code> — Simpan cepat\n"
            "• <code>/notes</code> — Lihat daftar catatan\n"
            "• <code>/searchnotes &lt;kata kunci&gt;</code> — Cari catatan",
            reply_markup=_notes_menu_keyboard(),
        )
    await callback.answer()


@router.message(Command("note"))
async def cmd_note(message: Message, state: FSMContext) -> None:
    if not message.from_user:
        return
    raw = extract_command_args(message.text)
    if "|" in raw:
        title, content = [p.strip() for p in raw.split("|", 1)]
        if title and content:
            note = await db.notes.create(message.from_user.id, title, content)
            await message.answer(f"Saved note <b>#{note.id}</b>: {escape_html(note.title)}")
            return
    await state.set_state(NoteStates.waiting_for_title)
    await message.answer("Send the title for your new note:", reply_markup=back_to_menu_keyboard("menu:notes"))


@router.message(Command("notes"))
async def cmd_notes_list(message: Message) -> None:
    if not message.from_user:
        return
    text, kb = await _render_notes_page(message.from_user.id, 0)
    await message.answer(text, reply_markup=kb)


@router.message(Command("searchnotes"))
async def cmd_search_notes(message: Message) -> None:
    if not message.from_user:
        return
    query = extract_command_args(message.text)
    if not query:
        await message.answer("Usage: <code>/searchnotes &lt;keyword&gt;</code>")
        return
    matches = await db.notes.search(message.from_user.id, query)
    if not matches:
        await message.answer("No matching notes found.")
        return
    lines = [f"<b>Note Search: {escape_html(query)}</b>\n"]
    for n in matches:
        lines.append(f"• <b>#{n.id} {escape_html(n.title)}</b>\n  {escape_html(n.content[:120])}")
    await message.answer("\n".join(lines))


@router.callback_query(F.data == "note:new")
async def cb_note_new(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(NoteStates.waiting_for_title)
    if callback.message:
        await callback.message.edit_text("Send the note title:", reply_markup=back_to_menu_keyboard("menu:notes"))
    await callback.answer()


@router.message(NoteStates.waiting_for_title)
async def state_note_title(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    await state.update_data(title=message.text.strip()[:120])
    await state.set_state(NoteStates.waiting_for_content)
    await message.answer("Now send the note content:")


@router.message(NoteStates.waiting_for_content)
async def state_note_content(message: Message, state: FSMContext) -> None:
    if not message.text or not message.from_user:
        return
    data = await state.get_data()
    await state.clear()
    note = await db.notes.create(
        user_id=message.from_user.id,
        title=str(data.get("title") or "Untitled"),
        content=message.text.strip(),
    )
    await message.answer(
        f"Note <b>#{note.id}</b> (<i>{escape_html(note.title)}</i>) saved.",
        reply_markup=_notes_menu_keyboard(),
    )


@router.callback_query(F.data == "note:search")
async def cb_note_search(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(NoteStates.waiting_for_search)
    if callback.message:
        await callback.message.edit_text("Send keyword to search your notes:", reply_markup=back_to_menu_keyboard("menu:notes"))
    await callback.answer()


@router.message(NoteStates.waiting_for_search)
async def state_note_search(message: Message, state: FSMContext) -> None:
    if not message.text or not message.from_user:
        return
    await state.clear()
    matches = await db.notes.search(message.from_user.id, message.text)
    if not matches:
        await message.answer("No notes matched your query.", reply_markup=_notes_menu_keyboard())
        return
    lines = [f"<b>Matching Notes ({len(matches)})</b>\n"]
    for n in matches:
        lines.append(f"• <b>#{n.id} {escape_html(n.title)}</b>\n  {escape_html(n.content[:140])}")
    await message.answer("\n".join(lines), reply_markup=_notes_menu_keyboard())


@router.callback_query(F.data.startswith("note:list:"))
async def cb_note_list(callback: CallbackQuery) -> None:
    page = int((callback.data or "note:list:0").split(":")[-1])
    text, kb = await _render_notes_page(callback.from_user.id, page)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb)
    await callback.answer()


@router.callback_query(F.data.startswith("note:view:"))
async def cb_note_view(callback: CallbackQuery) -> None:
    note_id = int((callback.data or "").split(":")[-1])
    note = await db.notes.get(note_id, callback.from_user.id)
    if not note:
        await callback.answer("Note not found.", show_alert=True)
        return
    if callback.message:
        await callback.message.edit_text(
            f"<b>#{note.id} — {escape_html(note.title)}</b>\n\n{escape_html(note.content)}",
            reply_markup=back_to_menu_keyboard("note:list:0"),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("note:del:"))
async def cb_note_del(callback: CallbackQuery) -> None:
    note_id = int((callback.data or "").split(":")[-1])
    ok = await db.notes.delete(note_id, callback.from_user.id)
    await callback.answer("Note deleted." if ok else "Note not found.")
    text, kb = await _render_notes_page(callback.from_user.id, 0)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb)
