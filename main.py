from __future__ import annotations

import asyncio
import contextlib

import uvicorn
from aiogram.types import BotCommand, ErrorEvent

from bot.database import db
from bot.loader import bot, dp
from bot.logger import logger
from bot.middlewares import UserContextMiddleware
from bot.scheduler import scheduler_manager
from config import settings
from handlers import register_all_routers
from jobs.cleanup_jobs import register_cleanup_jobs
from jobs.reminder_jobs import reconcile_reminders
from jobs.scheduled_jobs import register_recurring_system_jobs


async def set_default_commands() -> None:
    if bot is None:
        return
    commands = [
        BotCommand(command="start", description="Menu utama dark aesthetic"),
        BotCommand(command="help", description="Daftar perintah lengkap"),
        BotCommand(command="dl", description="Download video, audio, atau foto"),
        BotCommand(command="img", description="Download gambar / TikTok slide"),
        BotCommand(command="weather", description="Info cuaca & prakiraan 7 hari"),
        BotCommand(command="ai", description="Tanya asisten AI"),
        BotCommand(command="remind", description="Buat pengingat"),
        BotCommand(command="notes", description="Kelola catatan pribadi"),
        BotCommand(command="search", description="Cari di web"),
        BotCommand(command="scrape", description="Inspeksi metadata situs"),
        BotCommand(command="tools", description="QR, kalkulator, translate, konverter"),
        BotCommand(command="games", description="Main mini games"),
        BotCommand(command="github", description="Notifikasi GitHub trending harian"),
        BotCommand(command="profile", description="Profil & pengaturan"),
        BotCommand(command="cancel", description="Batalkan aksi saat ini"),
    ]
    await bot.set_my_commands(commands)


@dp.error()
async def global_error_handler(event: ErrorEvent) -> bool:
    logger.exception("Unhandled bot error: %s", event.exception)
    return True


async def on_startup() -> None:
    settings.ensure_directories()
    await db.initialize()
    scheduler_manager.start()
    await reconcile_reminders()
    await register_recurring_system_jobs()
    register_cleanup_jobs()
    await set_default_commands()
    logger.info(
        "Telegram Super Bot started (DB=%s, AI=%s)",
        "SQLite" if settings.is_sqlite else "PostgreSQL",
        settings.active_ai_provider or "disabled",
    )


async def on_shutdown() -> None:
    scheduler_manager.shutdown()
    await db.close()
    if bot is not None:
        await bot.session.close()
    logger.info("Telegram Super Bot shut down cleanly.")


async def main() -> None:
    if bot is None:
        raise RuntimeError(
            "BOT_TOKEN is missing. Copy .env.example to .env and set BOT_TOKEN before running."
        )

    middleware = UserContextMiddleware()
    dp.message.outer_middleware(middleware)
    dp.callback_query.outer_middleware(middleware)

    register_all_routers(dp)
    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)

    logger.info("Starting long polling...")
    web_task: asyncio.Task[None] | None = None
    web_server: uvicorn.Server | None = None

    if settings.web_dashboard_enabled:
        from web.app import create_web_app

        uv_config = uvicorn.Config(
            create_web_app(),
            host=settings.web_dashboard_host,
            port=settings.web_dashboard_port,
            log_level=settings.log_level.lower(),
            loop="asyncio",
        )
        web_server = uvicorn.Server(uv_config)
        web_task = asyncio.create_task(web_server.serve())
        logger.info(
            "Web Dashboard listening on http://%s:%s (SQLAdmin at /admin)",
            settings.web_dashboard_host,
            settings.web_dashboard_port,
        )

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        if web_server is not None:
            web_server.should_exit = True
        if web_task is not None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await web_task


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped by user/system signal.")
