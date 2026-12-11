from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from config import settings
from database.models import Base, BotSetting

DEFAULT_FEATURE_FLAGS: dict[str, str] = {
    "maintenance_mode": "true" if settings.maintenance_mode else "false",
    "feature_downloader": "true",
    "feature_weather": "true",
    "feature_scheduler": "true",
    "feature_ai": "true",
    "feature_scraper": "true",
    "feature_search": "true",
    "feature_rss": "true",
    "feature_monitoring": "true",
    "feature_games": "true",
    "feature_group": "true",
    "feature_channel": "true",
    "feature_notes": "true",
    "feature_translator": "true",
    "feature_calculator": "true",
    "feature_qr": "true",
    "feature_shortener": "true",
    "feature_file_converter": "true",
    "feature_text_tools": "true",
    "feature_github_trending": "true",
    "feature_inline": "true",
}


async def init_db(
    engine: AsyncEngine,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """Create database tables and seed default feature toggles idempotently."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        existing_rows = await session.execute(select(BotSetting.key))
        existing_keys = set(existing_rows.scalars().all())
        for key, value in DEFAULT_FEATURE_FLAGS.items():
            if key not in existing_keys:
                session.add(BotSetting(key=key, value=value))
        await session.commit()
