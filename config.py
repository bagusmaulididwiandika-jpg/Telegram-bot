from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    """Application configuration loaded from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Core Telegram Bot
    bot_token: str = Field(default="", alias="BOT_TOKEN")
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list, alias="ADMIN_IDS")

    # Database
    database_url: str = Field(
        default=f"sqlite+aiosqlite:///{(BASE_DIR / 'data' / 'superbot.db').as_posix()}",
        alias="DATABASE_URL",
    )
    scheduler_database_url: str = Field(default="", alias="SCHEDULER_DATABASE_URL")

    # AI Assistant (Optional, graceful degradation when missing)
    ai_provider: str = Field(default="auto", alias="AI_PROVIDER")
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-4-hydrogen", alias="GEMINI_MODEL")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    openai_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    ai_max_history: int = Field(default=16, alias="AI_MAX_HISTORY")

    # Web Search & URL Shortener
    search_provider: str = Field(default="duckduckgo", alias="SEARCH_PROVIDER")
    search_api_key: str = Field(default="", alias="SEARCH_API_KEY")
    shortener_api_url: str = Field(default="", alias="SHORTENER_API_URL")
    shortener_api_key: str = Field(default="", alias="SHORTENER_API_KEY")
    public_base_url: str = Field(default="", alias="PUBLIC_BASE_URL")

    # Operational Limits & Defaults
    default_timezone: str = Field(default="UTC", alias="DEFAULT_TIMEZONE")
    default_language: str = Field(default="en", alias="DEFAULT_LANGUAGE")
    max_download_size_mb: int = Field(default=48, alias="MAX_DOWNLOAD_SIZE_MB")
    max_scrape_bytes: int = Field(default=2 * 1024 * 1024, alias="MAX_SCRAPE_BYTES")
    http_timeout_seconds: int = Field(default=15, alias="HTTP_TIMEOUT_SECONDS")
    rate_limit_seconds: float = Field(default=1.0, alias="RATE_LIMIT_SECONDS")
    temp_cleanup_hours: int = Field(default=2, alias="TEMP_CLEANUP_HOURS")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    maintenance_mode: bool = Field(default=False, alias="MAINTENANCE_MODE")
    allow_registration: bool = Field(default=True, alias="ALLOW_REGISTRATION")

    # Web Dashboard (FastAPI + SQLAdmin)
    web_dashboard_enabled: bool = Field(default=True, alias="WEB_DASHBOARD_ENABLED")
    web_dashboard_host: str = Field(default="0.0.0.0", alias="WEB_DASHBOARD_HOST")
    web_dashboard_port: int = Field(default=8080, alias="WEB_DASHBOARD_PORT")
    web_admin_username: str = Field(default="admin", alias="WEB_ADMIN_USERNAME")
    web_admin_password: str = Field(default="superbot-admin", alias="WEB_ADMIN_PASSWORD")
    web_secret_key: str = Field(default="superbot-change-me-secret-key", alias="WEB_SECRET_KEY")

    # Filesystem directories
    base_dir: Path = BASE_DIR
    data_dir: Path = BASE_DIR / "data"
    downloads_dir: Path = BASE_DIR / "downloads"
    logs_dir: Path = BASE_DIR / "logs"
    cookies_dir: Path = BASE_DIR / "cookies"

    # Optional per-platform Netscape cookies.txt paths (Instagram intentionally excluded)
    youtube_cookies_file: str = Field(default="", alias="YOUTUBE_COOKIES_FILE")
    tiktok_cookies_file: str = Field(default="", alias="TIKTOK_COOKIES_FILE")
    facebook_cookies_file: str = Field(default="", alias="FACEBOOK_COOKIES_FILE")
    twitter_cookies_file: str = Field(default="", alias="TWITTER_COOKIES_FILE")
    pinterest_cookies_file: str = Field(default="", alias="PINTEREST_COOKIES_FILE")
    reddit_cookies_file: str = Field(default="", alias="REDDIT_COOKIES_FILE")

    @field_validator("admin_ids", mode="before")
    @classmethod
    def parse_admin_ids(cls, value: Any) -> list[int]:
        if value is None or value == "":
            return []
        if isinstance(value, int):
            return [value]
        if isinstance(value, (list, tuple, set)):
            return [int(v) for v in value if str(v).strip().lstrip("-").isdigit()]
        if isinstance(value, str):
            cleaned = value.strip().strip("[]")
            if not cleaned:
                return []
            result: list[int] = []
            for part in cleaned.split(","):
                item = part.strip().strip("'\"")
                if item.lstrip("-").isdigit():
                    result.append(int(item))
            return result
        return []

    @field_validator("ai_provider", mode="before")
    @classmethod
    def normalize_ai_provider(cls, value: Any) -> str:
        val = str(value or "auto").strip().lower()
        return val if val in {"auto", "gemini", "openai", "disabled"} else "auto"

    @field_validator("search_provider", mode="before")
    @classmethod
    def normalize_search_provider(cls, value: Any) -> str:
        val = str(value or "duckduckgo").strip().lower()
        return val if val in {"duckduckgo", "serper", "tavily"} else "duckduckgo"

    @property
    def max_download_size_bytes(self) -> int:
        return max(1, self.max_download_size_mb) * 1024 * 1024

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def active_ai_provider(self) -> str | None:
        if self.ai_provider == "disabled":
            return None
        if self.ai_provider == "gemini":
            return "gemini" if self.gemini_api_key.strip() else None
        if self.ai_provider == "openai":
            return "openai" if self.openai_api_key.strip() else None
        # auto mode
        if self.gemini_api_key.strip():
            return "gemini"
        if self.openai_api_key.strip():
            return "openai"
        return None

    @property
    def ai_enabled(self) -> bool:
        return self.active_ai_provider is not None

    @property
    def effective_scheduler_url(self) -> str:
        if self.scheduler_database_url.strip():
            return self.scheduler_database_url.strip()
        if self.database_url.startswith("sqlite+aiosqlite:///"):
            return self.database_url.replace("sqlite+aiosqlite:///", "sqlite:///", 1)
        if self.database_url.startswith("postgresql+asyncpg://"):
            return self.database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        return f"sqlite:///{(self.data_dir / 'scheduler.db').as_posix()}"

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.downloads_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.cookies_dir.mkdir(parents=True, exist_ok=True)

    def get_cookie_path(self, platform_key: str) -> Path | None:
        """Return Netscape cookies.txt path for a platform, or None if disabled/missing.

        Instagram intentionally never uses cookies.
        """
        key = platform_key.strip().lower()
        if key == "instagram":
            return None

        explicit_map = {
            "youtube": self.youtube_cookies_file,
            "tiktok": self.tiktok_cookies_file,
            "facebook": self.facebook_cookies_file,
            "twitter": self.twitter_cookies_file,
            "pinterest": self.pinterest_cookies_file,
            "reddit": self.reddit_cookies_file,
        }
        raw_explicit = explicit_map.get(key, "").strip()
        if raw_explicit:
            candidate = Path(raw_explicit)
            if not candidate.is_absolute():
                candidate = (self.base_dir / candidate).resolve()
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate

        default_file = self.cookies_dir / f"{key}.txt"
        if default_file.is_file() and default_file.stat().st_size > 0:
            return default_file
        return None


def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings


settings = get_settings()
