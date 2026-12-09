from __future__ import annotations

from config import Settings


def test_parse_admin_ids_variants() -> None:
    s1 = Settings(ADMIN_IDS="111, 222,333")
    assert s1.admin_ids == [111, 222, 333]

    s2 = Settings(ADMIN_IDS="")
    assert s2.admin_ids == []

    s3 = Settings(ADMIN_IDS="[444, 555]")
    assert s3.admin_ids == [444, 555]


def test_ai_provider_graceful_disable() -> None:
    s = Settings(GEMINI_API_KEY="", OPENAI_API_KEY="", AI_PROVIDER="auto")
    assert s.ai_enabled is False
    assert s.active_ai_provider is None

    s_gemini = Settings(GEMINI_API_KEY="test-key", AI_PROVIDER="auto")
    assert s_gemini.ai_enabled is True
    assert s_gemini.active_ai_provider == "gemini"

    s_openai = Settings(GEMINI_API_KEY="", OPENAI_API_KEY="sk-test", AI_PROVIDER="auto")
    assert s_openai.ai_enabled is True
    assert s_openai.active_ai_provider == "openai"


def test_scheduler_url_derivation() -> None:
    s_sqlite = Settings(DATABASE_URL="sqlite+aiosqlite:///data/test.db")
    assert s_sqlite.effective_scheduler_url == "sqlite:///data/test.db"

    s_pg = Settings(DATABASE_URL="postgresql+asyncpg://u:p@localhost:5432/bot")
    assert s_pg.effective_scheduler_url == "postgresql://u:p@localhost:5432/bot"
