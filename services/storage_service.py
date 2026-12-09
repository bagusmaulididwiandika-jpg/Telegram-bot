from __future__ import annotations

import asyncio
import shutil
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from bot.logger import logger
from config import settings


class StorageService:
    """Manages temporary download workspaces, cleanup, and database backups."""

    def create_job_dir(self, prefix: str = "job") -> Path:
        settings.ensure_directories()
        job_dir = settings.downloads_dir / f"{prefix}_{uuid.uuid4().hex[:12]}"
        job_dir.mkdir(parents=True, exist_ok=True)
        return job_dir

    def remove_dir_safe(self, path: Path | str | None) -> None:
        if not path:
            return
        target = Path(path).resolve()
        downloads_root = settings.downloads_dir.resolve()
        if target == downloads_root:
            return
        if str(target).startswith(str(downloads_root) + "/") or str(target).startswith(
            str(downloads_root) + "\\"
        ):
            shutil.rmtree(target, ignore_errors=True)

    def remove_file_safe(self, path: Path | str | None) -> None:
        if not path:
            return
        target = Path(path).resolve()
        downloads_root = settings.downloads_dir.resolve()
        if str(target).startswith(str(downloads_root) + "/") or str(target).startswith(
            str(downloads_root) + "\\"
        ):
            try:
                if target.is_file():
                    target.unlink(missing_ok=True)
            except Exception as exc:
                logger.debug("Failed deleting file %s: %s", target, exc)

    def cleanup_expired_downloads(self, max_age_hours: int | None = None) -> int:
        hours = max_age_hours if max_age_hours is not None else settings.temp_cleanup_hours
        cutoff = time.time() - (max(1, hours) * 3600)
        removed = 0
        settings.ensure_directories()
        for entry in settings.downloads_dir.iterdir():
            if entry.name == ".gitkeep":
                continue
            try:
                if entry.stat().st_mtime < cutoff:
                    if entry.is_dir():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        entry.unlink(missing_ok=True)
                    removed += 1
            except Exception as exc:
                logger.warning("Cleanup error for %s: %s", entry, exc)
        return removed

    def _sqlite_db_path(self) -> Path | None:
        url = settings.database_url
        if not url.startswith("sqlite"):
            return None
        raw_path = url.split(":///", 1)[-1]
        path = Path(raw_path)
        if not path.is_absolute():
            path = (settings.base_dir / path).resolve()
        return path

    async def create_backup(self) -> tuple[Path | None, str]:
        db_path = self._sqlite_db_path()
        if db_path is None:
            return None, "Automated file backup is supported for SQLite databases; use pg_dump for PostgreSQL."
        if not db_path.exists():
            return None, "Database file does not exist yet."

        backup_dir = settings.data_dir / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        dest = backup_dir / f"superbot_backup_{stamp}.db"

        def _do_backup() -> None:
            src_conn = sqlite3.connect(str(db_path))
            dst_conn = sqlite3.connect(str(dest))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

        await asyncio.to_thread(_do_backup)
        return dest, "Backup created successfully."

    async def restore_backup(self, uploaded_file: Path) -> tuple[bool, str]:
        db_path = self._sqlite_db_path()
        if db_path is None:
            return False, "Automated file restore is only available for SQLite databases."
        if not uploaded_file.exists():
            return False, "Uploaded backup file was not found."

        def _validate_and_restore() -> tuple[bool, str]:
            try:
                conn = sqlite3.connect(str(uploaded_file))
                cur = conn.execute("PRAGMA integrity_check;")
                result = cur.fetchone()
                conn.close()
                if not result or result[0] != "ok":
                    return False, "Backup file failed SQLite integrity check."
            except Exception as exc:
                return False, f"Invalid SQLite database file: {exc}"

            # Keep safety copy of current DB before replacing
            if db_path.exists():
                pre_restore = db_path.with_suffix(".pre_restore.db")
                shutil.copy2(db_path, pre_restore)
            shutil.copy2(uploaded_file, db_path)
            return True, "Database restored successfully. Restarting connections or bot is recommended."

        return await asyncio.to_thread(_validate_and_restore)


storage_service = StorageService()
