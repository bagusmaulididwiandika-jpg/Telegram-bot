from __future__ import annotations

from datetime import datetime, timedelta, timezone

from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from bot.database import db
from bot.loader import bot
from bot.logger import logger
from bot.scheduler import scheduler_manager
from bot.utils import escape_html
from database.models import ChannelSchedule
from services.github_service import github_service
from services.scraper_service import scraper_service


async def send_channel_post_job(post_id: int) -> None:
    if bot is None:
        return
    pending = await db.channels.list_pending()
    target = next((p for p in pending if p.id == post_id), None)
    if target is None:
        return

    try:
        if target.media_file_id:
            await bot.send_photo(
                chat_id=target.channel_id,
                photo=target.media_file_id,
                caption=target.content,
            )
        else:
            await bot.send_message(chat_id=target.channel_id, text=target.content)
        await db.channels.mark_sent(post_id)
    except Exception as exc:
        logger.error("Failed sending scheduled channel post #%s: %s", post_id, exc)


def schedule_channel_post(post: ChannelSchedule) -> None:
    run_at = post.schedule_at
    if run_at.tzinfo is None:
        run_at = run_at.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    target_dt = run_at if run_at > now else now + timedelta(seconds=3)
    scheduler_manager.scheduler.add_job(
        send_channel_post_job,
        trigger=DateTrigger(run_date=target_dt, timezone=timezone.utc),
        args=[post.id],
        id=f"channel_post_{post.id}",
        replace_existing=True,
    )


async def poll_rss_feeds_job() -> None:
    if bot is None:
        return
    enabled = await db.settings.get_bool("feature_rss", default=True)
    if not enabled:
        return

    subs = await db.rss.list_all_active()
    for sub in subs:
        try:
            feed, err = await scraper_service.fetch_rss(sub.feed_url, max_items=3)
            if not feed or err:
                continue
            entries = feed.get("entries") or []
            if not entries:
                continue
            latest = entries[0]
            latest_id = latest.get("id") or latest.get("link") or latest.get("title")
            if latest_id and latest_id != sub.last_entry_id:
                if sub.last_entry_id is not None:
                    msg = (
                        f"<b>RSS Update: {escape_html(sub.title)}</b>\n\n"
                        f"<b>{escape_html(latest['title'])}</b>\n"
                        f"{escape_html(latest.get('summary') or '')}\n"
                        f"{escape_html(latest.get('link') or '')}"
                    )
                    await bot.send_message(chat_id=sub.chat_id, text=msg, disable_web_page_preview=False)
                await db.rss.update_last_entry(sub.id, latest_id)
        except Exception as exc:
            logger.debug("RSS poll error for %s: %s", sub.feed_url, exc)


async def poll_monitored_sites_job() -> None:
    if bot is None:
        return
    enabled = await db.settings.get_bool("feature_monitoring", default=True)
    if not enabled:
        return

    sites = await db.monitors.list_all_active()
    for site in sites:
        try:
            res, err = await scraper_service.scrape_url(site.url)
            if not res or err:
                if site.last_status != 0:
                    await bot.send_message(
                        chat_id=site.chat_id,
                        text=(
                            f"<b>Site Monitor Alert: {escape_html(site.name or site.url)}</b>\n"
                            f"Status: Unreachable ({escape_html(err)})"
                        ),
                    )
                    await db.monitors.update_state(site.id, 0, site.last_hash)
                continue

            status_changed = site.last_status is not None and res.status_code != site.last_status
            hash_changed = site.last_hash is not None and res.content_hash != site.last_hash

            if status_changed or hash_changed:
                reasons: list[str] = []
                if status_changed:
                    reasons.append(f"HTTP {site.last_status} -> {res.status_code}")
                if hash_changed:
                    reasons.append("Page content changed")
                await bot.send_message(
                    chat_id=site.chat_id,
                    text=(
                        f"<b>Site Monitor Alert: {escape_html(site.name or res.title)}</b>\n"
                        f"URL: {escape_html(site.url)}\n"
                        f"Change: {', '.join(reasons)}\n"
                        f"Status: HTTP {res.status_code} ({res.elapsed_ms} ms)"
                    ),
                )
            await db.monitors.update_state(site.id, res.status_code, res.content_hash)
        except Exception as exc:
            logger.debug("Site monitor poll error for %s: %s", site.url, exc)


async def poll_github_trending_job(force: bool = False) -> int:
    """Send daily GitHub trending repositories to subscribed users."""
    if bot is None:
        return 0
    enabled = await db.settings.get_bool("feature_github_trending", default=True)
    if not enabled and not force:
        return 0

    subs = await db.github.list_active()
    if not subs:
        return 0

    today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cache: dict[str, str] = {}
    sent_count = 0

    for sub in subs:
        if not force and sub.last_sent_date == today_str:
            continue
        lang = (sub.language or "").strip().lower()
        try:
            if lang not in cache:
                repos, err = await github_service.fetch_daily_trending(language=lang, limit=8)
                if err or not repos:
                    continue
                cache[lang] = github_service.format_digest(repos, language=lang)
            await bot.send_message(
                chat_id=sub.chat_id,
                text=cache[lang],
                disable_web_page_preview=True,
            )
            await db.github.mark_sent_today(sub.id, today_str)
            sent_count += 1
        except Exception as exc:
            logger.debug("GitHub trending send error for chat %s: %s", sub.chat_id, exc)
    return sent_count


async def register_recurring_system_jobs() -> None:
    pending_posts = await db.channels.list_pending()
    for post in pending_posts:
        schedule_channel_post(post)

    scheduler_manager.scheduler.add_job(
        poll_rss_feeds_job,
        trigger=IntervalTrigger(minutes=10),
        id="system_rss_poller",
        replace_existing=True,
    )
    scheduler_manager.scheduler.add_job(
        poll_monitored_sites_job,
        trigger=IntervalTrigger(minutes=5),
        id="system_site_monitor_poller",
        replace_existing=True,
    )
    scheduler_manager.scheduler.add_job(
        poll_github_trending_job,
        trigger=CronTrigger(hour=8, minute=0, timezone="Asia/Jakarta"),
        id="system_github_daily_trending",
        replace_existing=True,
    )
    logger.info("Registered recurring RSS, monitor, GitHub daily trending, and channel jobs.")
