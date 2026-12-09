from __future__ import annotations

from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bot.logger import logger
from config import settings


class SchedulerManager:
    """Persistent APScheduler wrapper surviving restarts via SQLAlchemyJobStore."""

    def __init__(self) -> None:
        jobstores = {
            "default": SQLAlchemyJobStore(url=settings.effective_scheduler_url),
        }
        job_defaults = {
            "coalesce": True,
            "max_instances": 3,
            "misfire_grace_time": 300,
        }
        self.scheduler = AsyncIOScheduler(
            jobstores=jobstores,
            job_defaults=job_defaults,
            timezone="UTC",
        )
        self._started = False

    def start(self) -> None:
        if not self._started:
            self.scheduler.start()
            self._started = True
            logger.info("APScheduler started (jobstore: %s)", settings.effective_scheduler_url)

    def shutdown(self) -> None:
        if self._started:
            self.scheduler.shutdown(wait=False)
            self._started = False
            logger.info("APScheduler stopped cleanly.")

    def remove_job_safe(self, job_id: str) -> None:
        try:
            if self.scheduler.get_job(job_id):
                self.scheduler.remove_job(job_id)
        except Exception as exc:
            logger.debug("Could not remove job %s: %s", job_id, exc)


scheduler_manager = SchedulerManager()
