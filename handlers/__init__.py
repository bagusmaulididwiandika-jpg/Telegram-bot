from __future__ import annotations

from aiogram import Dispatcher

from handlers import (
    admin,
    ai,
    backup,
    calculator,
    channel,
    downloader,
    file_converter,
    games,
    group,
    help as help_handler,
    media,
    monitoring,
    notes,
    qr,
    reminders,
    rss,
    scheduler,
    scraper,
    search,
    shortener,
    start,
    text_tools,
    tools,
    translator,
    weather,
)


def register_all_routers(dp: Dispatcher) -> None:
    """Register all feature routers in deterministic priority order."""
    dp.include_routers(
        start.router,
        help_handler.router,
        admin.router,
        backup.router,
        downloader.router,
        media.router,
        weather.router,
        scraper.router,
        search.router,
        ai.router,
        reminders.router,
        scheduler.router,
        notes.router,
        tools.router,
        translator.router,
        calculator.router,
        qr.router,
        shortener.router,
        file_converter.router,
        text_tools.router,
        rss.router,
        monitoring.router,
        games.router,
        channel.router,
        # Group catch-all anti-spam message handler goes last
        group.router,
    )
