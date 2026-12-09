from __future__ import annotations

from apscheduler.triggers.interval import IntervalTrigger

from bot.logger import logger
from bot.scheduler import scheduler_manager
from services.storage_service import storage_service


async def cleanup_temp_files_job() -> None:
    removed = storage_service.cleanup_expired_downloads()
    if removed:
        logger.info("Temp cleanup removed %d expired item(s) from downloads/.", removed)


def register_cleanup_jobs() -> None:
    scheduler_manager.scheduler.add_job(
        cleanup_temp_files_job,
        trigger=IntervalTrigger(minutes=30),
        id="system_temp_cleanup",
        replace_existing=True,
    )
