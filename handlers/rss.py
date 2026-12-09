from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.utils import escape_html, extract_command_args, extract_first_url
from services.scraper_service import scraper_service

router = Router(name="rss")
router.message.filter(FeatureEnabledFilter("feature_rss"))
router.callback_query.filter(FeatureEnabledFilter("feature_rss"))


@router.message(Command("rss"))
async def cmd_rss_help(message: Message) -> None:
    await message.answer(
        "<b>RSS Feed Reader</b>\n\n"
        "• <code>/rss_check &lt;feed_url&gt;</code> — Read latest items now\n"
        "• <code>/rss_add &lt;feed_url&gt;</code> — Subscribe this chat to feed updates\n"
        "• <code>/rss_list</code> — List active subscriptions\n"
        "• <code>/rss_del &lt;id&gt;</code> — Unsubscribe by ID"
    )


@router.callback_query(F.data == "tool:rss")
async def cb_tool_rss(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "<b>RSS Feed Reader</b>\n\n"
            "• <code>/rss_check &lt;url&gt;</code> — Preview latest entries\n"
            "• <code>/rss_add &lt;url&gt;</code> — Subscribe to periodic updates\n"
            "• <code>/rss_list</code> — View subscriptions\n"
            "• <code>/rss_del &lt;id&gt;</code> — Remove subscription",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("rss_check"))
async def cmd_rss_check(message: Message) -> None:
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/rss_check https://example.com/feed.xml</code>")
        return
    feed, err = await scraper_service.fetch_rss(url, max_items=5)
    if not feed:
        await message.answer(escape_html(err))
        return
    entries = feed.get("entries") or []
    if not entries:
        await message.answer("Feed parsed successfully, but contains no entries.")
        return
    lines = [f"<b>RSS: {escape_html(feed['title'])}</b>\n"]
    for idx, item in enumerate(entries, start=1):
        lines.append(
            f"{idx}. <a href=\"{escape_html(item['link'])}\">{escape_html(item['title'])}</a>\n"
            f"   <i>{escape_html(item.get('published') or '')}</i>"
        )
    await message.answer("\n\n".join(lines), disable_web_page_preview=True)


@router.message(Command("rss_add"))
async def cmd_rss_add(message: Message) -> None:
    if not message.from_user:
        return
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/rss_add https://example.com/feed.xml</code>")
        return
    feed, err = await scraper_service.fetch_rss(url, max_items=1)
    if not feed:
        await message.answer(escape_html(err))
        return
    entries = feed.get("entries") or []
    last_id = entries[0]["id"] if entries else None
    sub = await db.rss.add_subscription(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        feed_url=url,
        title=feed["title"],
        last_entry_id=last_id,
    )
    await message.answer(
        f"Subscribed to <b>{escape_html(sub.title)}</b> (ID: <code>{sub.id}</code>). "
        "New entries will be posted automatically."
    )


@router.message(Command("rss_list"))
async def cmd_rss_list(message: Message) -> None:
    subs = await db.rss.list_by_chat(message.chat.id)
    if not subs:
        await message.answer("No active RSS subscriptions in this chat.")
        return
    lines = ["<b>Active RSS Subscriptions</b>\n"]
    for sub in subs:
        lines.append(f"• ID <code>{sub.id}</code> — <b>{escape_html(sub.title)}</b>\n  {escape_html(sub.feed_url)}")
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(Command("rss_del"))
async def cmd_rss_del(message: Message) -> None:
    arg = extract_command_args(message.text)
    if not arg.isdigit():
        await message.answer("Usage: <code>/rss_del &lt;subscription_id&gt;</code>")
        return
    ok = await db.rss.delete(int(arg), message.chat.id)
    await message.answer("RSS subscription removed." if ok else "Subscription ID not found in this chat.")
