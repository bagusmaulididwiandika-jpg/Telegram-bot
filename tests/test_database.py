from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bot.database import DatabaseManager


def test_database_crud_lifecycle(tmp_path: Path) -> None:
    db_file = tmp_path / "test_superbot.db"
    manager = DatabaseManager(database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}")

    async def _run() -> None:
        await manager.initialize()

        user = await manager.users.upsert_user(
            user_id=123456,
            username="alice",
            first_name="Alice",
            is_admin=True,
        )
        assert user is not None
        assert user.id == 123456
        assert user.is_admin is True

        await manager.users.increment_commands(123456)
        refreshed = await manager.users.get_by_id(123456)
        assert refreshed is not None
        assert refreshed.commands_count == 1

        note = await manager.notes.create(123456, "Deploy", "Run python main.py")
        assert note.id > 0
        notes, total = await manager.notes.list_by_user(123456)
        assert total == 1
        assert notes[0].title == "Deploy"

        rem = await manager.reminders.create(
            user_id=123456,
            chat_id=123456,
            message="Standup",
            schedule_type="daily",
            run_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        assert rem.id > 0
        assert len(await manager.reminders.list_by_user(123456)) == 1
        assert await manager.reminders.delete(rem.id, 123456) is True

        summary = await manager.stats.get_summary()
        assert summary["total_users"] == 1
        assert summary["total_notes"] == 1

        await manager.close()

    asyncio.run(_run())
