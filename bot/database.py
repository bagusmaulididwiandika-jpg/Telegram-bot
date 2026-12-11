from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from config import settings
from database.migrations import init_db
from database.repositories import (
    AIRepository,
    ChannelRepository,
    GameRepository,
    GitHubRepository,
    GroupRepository,
    MonitorRepository,
    NoteRepository,
    ReminderRepository,
    RSSRepository,
    SettingsRepository,
    ShortUrlRepository,
    StatsRepository,
    UserRepository,
)


class DatabaseManager:
    """Central async SQLAlchemy 2.0 database and repository container."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or settings.database_url
        engine_kwargs: dict[str, object] = {"echo": False, "future": True}
        if not self.database_url.startswith("sqlite"):
            engine_kwargs["pool_pre_ping"] = True
            engine_kwargs["pool_size"] = 10
            engine_kwargs["max_overflow"] = 20

        self.engine: AsyncEngine = create_async_engine(self.database_url, **engine_kwargs)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        # Repositories
        self.users = UserRepository(self.session_factory)
        self.notes = NoteRepository(self.session_factory)
        self.reminders = ReminderRepository(self.session_factory)
        self.ai = AIRepository(self.session_factory)
        self.rss = RSSRepository(self.session_factory)
        self.monitors = MonitorRepository(self.session_factory)
        self.short_urls = ShortUrlRepository(self.session_factory)
        self.groups = GroupRepository(self.session_factory)
        self.channels = ChannelRepository(self.session_factory)
        self.settings = SettingsRepository(self.session_factory)
        self.games = GameRepository(self.session_factory)
        self.github = GitHubRepository(self.session_factory)
        self.stats = StatsRepository(self.session_factory)

    async def initialize(self) -> None:
        await init_db(self.engine, self.session_factory)

    async def close(self) -> None:
        await self.engine.dispose()


db = DatabaseManager()
