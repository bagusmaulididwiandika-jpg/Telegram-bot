from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.database import db
from bot.filters import FeatureEnabledFilter
from bot.keyboards import back_to_menu_keyboard
from bot.utils import escape_html, extract_command_args, extract_first_url
from services.scraper_service import scraper_service

router = Router(name="monitoring")
router.message.filter(FeatureEnabledFilter("feature_monitoring"))
router.callback_query.filter(FeatureEnabledFilter("feature_monitoring"))


@router.message(Command("monitor"))
async def cmd_monitor_help(message: Message) -> None:
    await message.answer(
        "<b>Website Monitoring & Change Detection</b>\n\n"
        "• <code>/monitor_add &lt;url&gt; [label]</code> — Monitor status & content changes\n"
        "• <code>/monitor_list</code> — List monitored sites\n"
        "• <code>/monitor_check &lt;url&gt;</code> — Run immediate check\n"
        "• <code>/monitor_del &lt;id&gt;</code> — Remove monitored site"
    )


@router.callback_query(F.data == "tool:monitor")
async def cb_tool_monitor(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            "<b>Website Monitoring</b>\n\n"
            "• <code>/monitor_add &lt;url&gt; [label]</code> — Watch uptime & page changes\n"
            "• <code>/monitor_list</code> — View active monitors\n"
            "• <code>/monitor_check &lt;url&gt;</code> — Instant check\n"
            "• <code>/monitor_del &lt;id&gt;</code> — Delete monitor",
            reply_markup=back_to_menu_keyboard("menu:tools"),
        )
    await callback.answer()


@router.message(Command("monitor_check"))
async def cmd_monitor_check(message: Message) -> None:
    url = extract_first_url(extract_command_args(message.text))
    if not url:
        await message.answer("Usage: <code>/monitor_check https://example.com</code>")
        return
    res, err = await scraper_service.scrape_url(url)
    if not res:
        await message.answer(f"<b>Monitor Check Failed:</b> {escape_html(err)}")
        return
    await message.answer(
        f"<b>Monitor Check</b>\n\n"
        f"• <b>URL:</b> {escape_html(res.final_url)}\n"
        f"• <b>Status:</b> <code>HTTP {res.status_code}</code> ({res.elapsed_ms} ms)\n"
        f"• <b>Title:</b> {escape_html(res.title)}\n"
        f"• <b>Content Hash:</b> <code>{res.content_hash[:16]}</code>",
        disable_web_page_preview=True,
    )


@router.message(Command("monitor_add"))
async def cmd_monitor_add(message: Message) -> None:
    if not message.from_user:
        return
    raw = extract_command_args(message.text)
    url = extract_first_url(raw)
    if not url:
        await message.answer("Usage: <code>/monitor_add https://example.com [label]</code>")
        return
    label = raw.replace(url, "", 1).strip()
    res, err = await scraper_service.scrape_url(url)
    if not res:
        await message.answer(escape_html(err))
        return
    site = await db.monitors.add_site(
        user_id=message.from_user.id,
        chat_id=message.chat.id,
        url=url,
        name=label or res.title,
        status=res.status_code,
        content_hash=res.content_hash,
    )
    await message.answer(
        f"Monitoring started for <b>{escape_html(site.name)}</b> (ID: <code>{site.id}</code>).\n"
        f"Baseline: <code>HTTP {res.status_code}</code> | Hash: <code>{res.content_hash[:12]}</code>",
        disable_web_page_preview=True,
    )


@router.message(Command("monitor_list"))
async def cmd_monitor_list(message: Message) -> None:
    sites = await db.monitors.list_by_chat(message.chat.id)
    if not sites:
        await message.answer("No active website monitors in this chat.")
        return
    lines = ["<b>Monitored Websites</b>\n"]
    for site in sites:
        lines.append(
            f"• ID <code>{site.id}</code> — <b>{escape_html(site.name or site.url)}</b>\n"
            f"  Status: <code>{site.last_status}</code> | {escape_html(site.url)}"
        )
    await message.answer("\n".join(lines), disable_web_page_preview=True)


@router.message(Command("monitor_del"))
async def cmd_monitor_del(message: Message) -> None:
    arg = extract_command_args(message.text)
    if not arg.isdigit():
        await message.answer("Usage: <code>/monitor_del &lt;monitor_id&gt;</code>")
        return
    ok = await db.monitors.delete(int(arg), message.chat.id)
    await message.answer("Monitor removed." if ok else "Monitor ID not found in this chat.")
