from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from database.models import (
    AIConversation,
    BotSetting,
    ChannelSchedule,
    DownloadLog,
    GameScore,
    GitHubSubscription,
    GroupConfig,
    GroupWarning,
    MonitoredSite,
    Note,
    Reminder,
    RSSSubscription,
    ShortUrl,
    User,
    utc_now,
)


class UserRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def get_by_id(self, user_id: int) -> User | None:
        async with self.session_factory() as session:
            return await session.get(User, user_id)

    async def upsert_user(
        self,
        user_id: int,
        username: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        language_code: str | None = None,
        is_admin: bool = False,
        default_timezone: str = "UTC",
        allow_registration: bool = True,
    ) -> User | None:
        async with self.session_factory() as session:
            user = await session.get(User, user_id)
            now = utc_now()
            if user is None:
                if not allow_registration and not is_admin:
                    return None
                user = User(
                    id=user_id,
                    username=username,
                    first_name=first_name,
                    last_name=last_name,
                    language_code=(language_code or "en")[:16],
                    timezone=default_timezone,
                    is_admin=is_admin,
                    first_seen=now,
                    last_active=now,
                    preferences={},
                )
                session.add(user)
            else:
                user.username = username
                user.first_name = first_name
                user.last_name = last_name
                user.last_active = now
                if is_admin:
                    user.is_admin = True
            await session.commit()
            await session.refresh(user)
            return user

    async def increment_commands(self, user_id: int) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(commands_count=User.commands_count + 1, last_active=utc_now())
            )
            await session.commit()

    async def increment_downloads(self, user_id: int) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(downloads_count=User.downloads_count + 1, last_active=utc_now())
            )
            await session.commit()

    async def set_language(self, user_id: int, language_code: str) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(User).where(User.id == user_id).values(language_code=language_code[:16])
            )
            await session.commit()

    async def set_timezone(self, user_id: int, tz_name: str) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(User).where(User.id == user_id).values(timezone=tz_name[:64])
            )
            await session.commit()

    async def set_ai_model(self, user_id: int, model_name: str | None) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(User).where(User.id == user_id).values(ai_model=model_name)
            )
            await session.commit()

    async def update_preference(self, user_id: int, key: str, value: Any) -> dict[str, Any]:
        async with self.session_factory() as session:
            user = await session.get(User, user_id)
            if not user:
                return {}
            prefs = dict(user.preferences or {})
            prefs[key] = value
            user.preferences = prefs
            await session.commit()
            return prefs

    async def set_ban_status(self, user_id: int, banned: bool, reason: str | None = None) -> bool:
        async with self.session_factory() as session:
            user = await session.get(User, user_id)
            if not user:
                return False
            user.is_banned = banned
            user.ban_reason = reason if banned else None
            await session.commit()
            return True

    async def list_users(self, offset: int = 0, limit: int = 10) -> tuple[list[User], int]:
        async with self.session_factory() as session:
            total = (await session.execute(select(func.count(User.id)))).scalar_one()
            rows = await session.execute(
                select(User).order_by(User.last_active.desc()).offset(offset).limit(limit)
            )
            return list(rows.scalars().all()), int(total)

    async def get_all_active_user_ids(self) -> list[int]:
        async with self.session_factory() as session:
            rows = await session.execute(select(User.id).where(User.is_banned.is_(False)))
            return list(rows.scalars().all())


class NoteRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def create(self, user_id: int, title: str, content: str, tags: str = "") -> Note:
        async with self.session_factory() as session:
            note = Note(user_id=user_id, title=title[:120], content=content, tags=tags[:255])
            session.add(note)
            await session.commit()
            await session.refresh(note)
            return note

    async def list_by_user(self, user_id: int, offset: int = 0, limit: int = 10) -> tuple[list[Note], int]:
        async with self.session_factory() as session:
            total = (
                await session.execute(select(func.count(Note.id)).where(Note.user_id == user_id))
            ).scalar_one()
            rows = await session.execute(
                select(Note)
                .where(Note.user_id == user_id)
                .order_by(Note.updated_at.desc())
                .offset(offset)
                .limit(limit)
            )
            return list(rows.scalars().all()), int(total)

    async def search(self, user_id: int, query: str) -> list[Note]:
        async with self.session_factory() as session:
            pattern = f"%{query.strip()}%"
            rows = await session.execute(
                select(Note)
                .where(
                    Note.user_id == user_id,
                    (Note.title.ilike(pattern)) | (Note.content.ilike(pattern)) | (Note.tags.ilike(pattern)),
                )
                .order_by(Note.updated_at.desc())
                .limit(20)
            )
            return list(rows.scalars().all())

    async def get(self, note_id: int, user_id: int) -> Note | None:
        async with self.session_factory() as session:
            row = await session.execute(
                select(Note).where(Note.id == note_id, Note.user_id == user_id)
            )
            return row.scalar_one_or_none()

    async def delete(self, note_id: int, user_id: int) -> bool:
        async with self.session_factory() as session:
            res = await session.execute(
                delete(Note).where(Note.id == note_id, Note.user_id == user_id)
            )
            await session.commit()
            return (res.rowcount or 0) > 0


class ReminderRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def create(
        self,
        user_id: int,
        chat_id: int,
        message: str,
        schedule_type: str,
        run_at: datetime,
        tz_name: str = "UTC",
        cron_expr: str | None = None,
    ) -> Reminder:
        async with self.session_factory() as session:
            rem = Reminder(
                user_id=user_id,
                chat_id=chat_id,
                message=message,
                schedule_type=schedule_type,
                run_at=run_at,
                timezone=tz_name,
                cron_expr=cron_expr,
                is_active=True,
            )
            session.add(rem)
            await session.commit()
            await session.refresh(rem)
            return rem

    async def get(self, reminder_id: int, user_id: int | None = None) -> Reminder | None:
        async with self.session_factory() as session:
            stmt = select(Reminder).where(Reminder.id == reminder_id)
            if user_id is not None:
                stmt = stmt.where(Reminder.user_id == user_id)
            row = await session.execute(stmt)
            return row.scalar_one_or_none()

    async def list_by_user(self, user_id: int, active_only: bool = True) -> list[Reminder]:
        async with self.session_factory() as session:
            stmt = select(Reminder).where(Reminder.user_id == user_id)
            if active_only:
                stmt = stmt.where(Reminder.is_active.is_(True))
            stmt = stmt.order_by(Reminder.run_at.asc()).limit(50)
            rows = await session.execute(stmt)
            return list(rows.scalars().all())

    async def list_all_active(self) -> list[Reminder]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(Reminder).where(Reminder.is_active.is_(True)).order_by(Reminder.run_at.asc())
            )
            return list(rows.scalars().all())

    async def update_message(self, reminder_id: int, user_id: int, new_message: str) -> bool:
        async with self.session_factory() as session:
            res = await session.execute(
                update(Reminder)
                .where(Reminder.id == reminder_id, Reminder.user_id == user_id)
                .values(message=new_message)
            )
            await session.commit()
            return (res.rowcount or 0) > 0

    async def update_run_at(self, reminder_id: int, run_at: datetime) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(Reminder)
                .where(Reminder.id == reminder_id)
                .values(run_at=run_at, last_run=utc_now())
            )
            await session.commit()

    async def deactivate(self, reminder_id: int) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(Reminder)
                .where(Reminder.id == reminder_id)
                .values(is_active=False, last_run=utc_now())
            )
            await session.commit()

    async def delete(self, reminder_id: int, user_id: int) -> bool:
        async with self.session_factory() as session:
            res = await session.execute(
                delete(Reminder).where(Reminder.id == reminder_id, Reminder.user_id == user_id)
            )
            await session.commit()
            return (res.rowcount or 0) > 0


class AIRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def add_turn(self, user_id: int, role: str, content: str, provider: str, model: str) -> None:
        async with self.session_factory() as session:
            session.add(
                AIConversation(
                    user_id=user_id,
                    role=role,
                    content=content,
                    provider=provider,
                    model=model,
                )
            )
            await session.commit()

    async def get_history(self, user_id: int, limit: int = 16) -> list[AIConversation]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(AIConversation)
                .where(AIConversation.user_id == user_id)
                .order_by(AIConversation.created_at.desc(), AIConversation.id.desc())
                .limit(limit)
            )
            items = list(rows.scalars().all())
            items.reverse()
            return items

    async def clear_history(self, user_id: int) -> int:
        async with self.session_factory() as session:
            res = await session.execute(
                delete(AIConversation).where(AIConversation.user_id == user_id)
            )
            await session.commit()
            return int(res.rowcount or 0)


class RSSRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def add_subscription(
        self, user_id: int, chat_id: int, feed_url: str, title: str, last_entry_id: str | None
    ) -> RSSSubscription:
        async with self.session_factory() as session:
            sub = RSSSubscription(
                user_id=user_id,
                chat_id=chat_id,
                feed_url=feed_url,
                title=title[:255],
                last_entry_id=last_entry_id,
                last_checked=utc_now(),
                is_active=True,
            )
            session.add(sub)
            await session.commit()
            await session.refresh(sub)
            return sub

    async def list_by_chat(self, chat_id: int) -> list[RSSSubscription]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(RSSSubscription)
                .where(RSSSubscription.chat_id == chat_id, RSSSubscription.is_active.is_(True))
                .order_by(RSSSubscription.id.desc())
            )
            return list(rows.scalars().all())

    async def list_all_active(self) -> list[RSSSubscription]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(RSSSubscription).where(RSSSubscription.is_active.is_(True))
            )
            return list(rows.scalars().all())

    async def update_last_entry(self, sub_id: int, entry_id: str | None) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(RSSSubscription)
                .where(RSSSubscription.id == sub_id)
                .values(last_entry_id=entry_id, last_checked=utc_now())
            )
            await session.commit()

    async def delete(self, sub_id: int, chat_id: int) -> bool:
        async with self.session_factory() as session:
            res = await session.execute(
                delete(RSSSubscription).where(
                    RSSSubscription.id == sub_id, RSSSubscription.chat_id == chat_id
                )
            )
            await session.commit()
            return (res.rowcount or 0) > 0


class MonitorRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def add_site(
        self,
        user_id: int,
        chat_id: int,
        url: str,
        name: str,
        status: int | None,
        content_hash: str | None,
    ) -> MonitoredSite:
        async with self.session_factory() as session:
            site = MonitoredSite(
                user_id=user_id,
                chat_id=chat_id,
                url=url,
                name=name[:120],
                last_status=status,
                last_hash=content_hash,
                last_checked=utc_now(),
                is_active=True,
            )
            session.add(site)
            await session.commit()
            await session.refresh(site)
            return site

    async def list_by_chat(self, chat_id: int) -> list[MonitoredSite]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(MonitoredSite)
                .where(MonitoredSite.chat_id == chat_id, MonitoredSite.is_active.is_(True))
                .order_by(MonitoredSite.id.desc())
            )
            return list(rows.scalars().all())

    async def list_all_active(self) -> list[MonitoredSite]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(MonitoredSite).where(MonitoredSite.is_active.is_(True))
            )
            return list(rows.scalars().all())

    async def update_state(self, site_id: int, status: int | None, content_hash: str | None) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(MonitoredSite)
                .where(MonitoredSite.id == site_id)
                .values(last_status=status, last_hash=content_hash, last_checked=utc_now())
            )
            await session.commit()

    async def delete(self, site_id: int, chat_id: int) -> bool:
        async with self.session_factory() as session:
            res = await session.execute(
                delete(MonitoredSite).where(
                    MonitoredSite.id == site_id, MonitoredSite.chat_id == chat_id
                )
            )
            await session.commit()
            return (res.rowcount or 0) > 0


class ShortUrlRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def create(self, user_id: int, code: str, original_url: str) -> ShortUrl:
        async with self.session_factory() as session:
            item = ShortUrl(user_id=user_id, code=code, original_url=original_url)
            session.add(item)
            await session.commit()
            await session.refresh(item)
            return item

    async def get_by_code(self, code: str) -> ShortUrl | None:
        async with self.session_factory() as session:
            row = await session.execute(select(ShortUrl).where(ShortUrl.code == code))
            return row.scalar_one_or_none()

    async def increment_clicks(self, code: str) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(ShortUrl).where(ShortUrl.code == code).values(clicks=ShortUrl.clicks + 1)
            )
            await session.commit()

    async def list_by_user(self, user_id: int) -> list[ShortUrl]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(ShortUrl)
                .where(ShortUrl.user_id == user_id)
                .order_by(ShortUrl.created_at.desc())
                .limit(20)
            )
            return list(rows.scalars().all())


class GroupRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def get_or_create(self, chat_id: int, title: str = "") -> GroupConfig:
        async with self.session_factory() as session:
            cfg = await session.get(GroupConfig, chat_id)
            if cfg is None:
                cfg = GroupConfig(chat_id=chat_id, title=title[:255])
                session.add(cfg)
                await session.commit()
                await session.refresh(cfg)
            elif title and cfg.title != title[:255]:
                cfg.title = title[:255]
                await session.commit()
            return cfg

    async def update_config(self, chat_id: int, **kwargs: Any) -> GroupConfig:
        async with self.session_factory() as session:
            cfg = await session.get(GroupConfig, chat_id)
            if cfg is None:
                cfg = GroupConfig(chat_id=chat_id)
                session.add(cfg)
            for key, value in kwargs.items():
                if hasattr(cfg, key):
                    setattr(cfg, key, value)
            await session.commit()
            await session.refresh(cfg)
            return cfg

    async def add_warning(self, chat_id: int, user_id: int, issued_by: int, reason: str) -> int:
        async with self.session_factory() as session:
            session.add(
                GroupWarning(
                    chat_id=chat_id,
                    user_id=user_id,
                    issued_by=issued_by,
                    reason=reason[:255],
                )
            )
            await session.commit()
            count = (
                await session.execute(
                    select(func.count(GroupWarning.id)).where(
                        GroupWarning.chat_id == chat_id, GroupWarning.user_id == user_id
                    )
                )
            ).scalar_one()
            return int(count)

    async def clear_warnings(self, chat_id: int, user_id: int) -> None:
        async with self.session_factory() as session:
            await session.execute(
                delete(GroupWarning).where(
                    GroupWarning.chat_id == chat_id, GroupWarning.user_id == user_id
                )
            )
            await session.commit()

    async def get_warning_count(self, chat_id: int, user_id: int) -> int:
        async with self.session_factory() as session:
            count = (
                await session.execute(
                    select(func.count(GroupWarning.id)).where(
                        GroupWarning.chat_id == chat_id, GroupWarning.user_id == user_id
                    )
                )
            ).scalar_one()
            return int(count)


class ChannelRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def schedule_post(
        self,
        user_id: int,
        channel_id: str,
        content: str,
        schedule_at: datetime,
        media_file_id: str | None = None,
    ) -> ChannelSchedule:
        async with self.session_factory() as session:
            post = ChannelSchedule(
                user_id=user_id,
                channel_id=channel_id,
                content=content,
                schedule_at=schedule_at,
                media_file_id=media_file_id,
                is_sent=False,
            )
            session.add(post)
            await session.commit()
            await session.refresh(post)
            return post

    async def list_pending(self) -> list[ChannelSchedule]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(ChannelSchedule)
                .where(ChannelSchedule.is_sent.is_(False))
                .order_by(ChannelSchedule.schedule_at.asc())
            )
            return list(rows.scalars().all())

    async def mark_sent(self, post_id: int) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(ChannelSchedule).where(ChannelSchedule.id == post_id).values(is_sent=True)
            )
            await session.commit()


class SettingsRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def get(self, key: str, default: str = "") -> str:
        async with self.session_factory() as session:
            item = await session.get(BotSetting, key)
            return item.value if item else default

    async def get_bool(self, key: str, default: bool = True) -> bool:
        val = await self.get(key, "true" if default else "false")
        return val.strip().lower() in {"1", "true", "yes", "on"}

    async def set(self, key: str, value: str) -> None:
        async with self.session_factory() as session:
            item = await session.get(BotSetting, key)
            if item is None:
                session.add(BotSetting(key=key, value=value))
            else:
                item.value = value
            await session.commit()

    async def get_all(self) -> dict[str, str]:
        async with self.session_factory() as session:
            rows = await session.execute(select(BotSetting).order_by(BotSetting.key.asc()))
            return {row.key: row.value for row in rows.scalars().all()}


class GameRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def record_result(self, user_id: int, game_name: str, won: bool, score: int = 0) -> GameScore:
        async with self.session_factory() as session:
            row = await session.execute(
                select(GameScore).where(
                    GameScore.user_id == user_id, GameScore.game_name == game_name
                )
            )
            record = row.scalar_one_or_none()
            if record is None:
                record = GameScore(
                    user_id=user_id,
                    game_name=game_name,
                    wins=1 if won else 0,
                    plays=1,
                    high_score=score,
                )
                session.add(record)
            else:
                record.plays += 1
                if won:
                    record.wins += 1
                if score > record.high_score:
                    record.high_score = score
            await session.commit()
            await session.refresh(record)
            return record

    async def leaderboard(self, game_name: str | None = None, limit: int = 10) -> list[tuple[GameScore, User]]:
        async with self.session_factory() as session:
            stmt = select(GameScore, User).join(User, GameScore.user_id == User.id)
            if game_name:
                stmt = stmt.where(GameScore.game_name == game_name)
            stmt = stmt.order_by(GameScore.wins.desc(), GameScore.high_score.desc()).limit(limit)
            rows = await session.execute(stmt)
            return list(rows.all())


class StatsRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def log_download(
        self,
        user_id: int,
        url: str,
        platform: str,
        format_type: str,
        status: str,
        file_size_bytes: int | None = None,
    ) -> None:
        async with self.session_factory() as session:
            session.add(
                DownloadLog(
                    user_id=user_id,
                    url=url[:1000],
                    platform=platform[:64],
                    format_type=format_type[:32],
                    status=status[:32],
                    file_size_bytes=file_size_bytes,
                )
            )
            await session.commit()

    async def get_summary(self) -> dict[str, Any]:
        async with self.session_factory() as session:
            total_users = (await session.execute(select(func.count(User.id)))).scalar_one()
            banned_users = (
                await session.execute(select(func.count(User.id)).where(User.is_banned.is_(True)))
            ).scalar_one()
            since_24h = datetime.now(timezone.utc) - timedelta(hours=24)
            active_24h = (
                await session.execute(select(func.count(User.id)).where(User.last_active >= since_24h))
            ).scalar_one()
            total_commands = (
                await session.execute(select(func.coalesce(func.sum(User.commands_count), 0)))
            ).scalar_one()
            total_downloads = (
                await session.execute(select(func.coalesce(func.sum(User.downloads_count), 0)))
            ).scalar_one()
            active_reminders = (
                await session.execute(
                    select(func.count(Reminder.id)).where(Reminder.is_active.is_(True))
                )
            ).scalar_one()
            total_notes = (await session.execute(select(func.count(Note.id)))).scalar_one()
            active_rss = (
                await session.execute(
                    select(func.count(RSSSubscription.id)).where(RSSSubscription.is_active.is_(True))
                )
            ).scalar_one()
            active_monitors = (
                await session.execute(
                    select(func.count(MonitoredSite.id)).where(MonitoredSite.is_active.is_(True))
                )
            ).scalar_one()
            active_github_subs = (
                await session.execute(
                    select(func.count(GitHubSubscription.id)).where(GitHubSubscription.is_active.is_(True))
                )
            ).scalar_one()
            return {
                "total_users": int(total_users or 0),
                "banned_users": int(banned_users or 0),
                "active_24h": int(active_24h or 0),
                "total_commands": int(total_commands or 0),
                "total_downloads": int(total_downloads or 0),
                "active_reminders": int(active_reminders or 0),
                "total_notes": int(total_notes or 0),
                "active_rss": int(active_rss or 0),
                "active_monitors": int(active_monitors or 0),
                "active_github_subs": int(active_github_subs or 0),
            }


class GitHubRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self.session_factory = session_factory

    async def get_by_user(self, user_id: int) -> GitHubSubscription | None:
        async with self.session_factory() as session:
            row = await session.execute(
                select(GitHubSubscription).where(GitHubSubscription.user_id == user_id)
            )
            return row.scalar_one_or_none()

    async def set_subscription(
        self,
        user_id: int,
        chat_id: int,
        is_active: bool,
        language: str | None = None,
    ) -> GitHubSubscription:
        async with self.session_factory() as session:
            row = await session.execute(
                select(GitHubSubscription).where(GitHubSubscription.user_id == user_id)
            )
            sub = row.scalar_one_or_none()
            if sub is None:
                sub = GitHubSubscription(
                    user_id=user_id,
                    chat_id=chat_id,
                    is_active=is_active,
                    language=(language or "").strip().lower(),
                )
                session.add(sub)
            else:
                sub.chat_id = chat_id
                sub.is_active = is_active
                if language is not None:
                    sub.language = language.strip().lower()
            await session.commit()
            await session.refresh(sub)
            return sub

    async def toggle(self, user_id: int, chat_id: int) -> GitHubSubscription:
        existing = await self.get_by_user(user_id)
        next_state = True if existing is None else not existing.is_active
        return await self.set_subscription(user_id, chat_id, next_state)

    async def set_language(self, user_id: int, chat_id: int, language: str) -> GitHubSubscription:
        existing = await self.get_by_user(user_id)
        active = True if existing is None else existing.is_active
        return await self.set_subscription(user_id, chat_id, active, language=language)

    async def list_active(self) -> list[GitHubSubscription]:
        async with self.session_factory() as session:
            rows = await session.execute(
                select(GitHubSubscription).where(GitHubSubscription.is_active.is_(True))
            )
            return list(rows.scalars().all())

    async def mark_sent_today(self, sub_id: int, date_str: str) -> None:
        async with self.session_factory() as session:
            await session.execute(
                update(GitHubSubscription)
                .where(GitHubSubscription.id == sub_id)
                .values(last_sent_date=date_str)
            )
            await session.commit()
