from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from bot.database import DatabaseManager
from config import settings
from handlers.inline import handle_inline_query
from services.booru_service import MAX_BOORU_COUNT, BooruService
from services.github_service import GitHubTrendingService
from web.app import create_web_app


@pytest.mark.asyncio
async def test_github_subscription_crud_and_parser(tmp_path) -> None:
    db_file = tmp_path / "test_gh.db"
    manager = DatabaseManager(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await manager.initialize()
    try:
        sub = await manager.github.toggle(1001, 1001)
        assert sub.is_active is True

        sub2 = await manager.github.set_language(1001, 1001, "python")
        assert sub2.language == "python"
        assert sub2.is_active is True

        active = await manager.github.list_active()
        assert len(active) == 1
        assert active[0].user_id == 1001

        await manager.github.mark_sent_today(sub2.id, "2026-12-11")
        fetched = await manager.github.get_by_user(1001)
        assert fetched is not None
        assert fetched.last_sent_date == "2026-12-11"

        toggled_off = await manager.github.toggle(1001, 1001)
        assert toggled_off.is_active is False
    finally:
        await manager.close()


def test_github_trending_html_parser_and_digest() -> None:
    sample_html = """
    <html><body>
      <article class="Box-row">
        <h2><a href="/octocat/Hello-World">octocat / Hello-World</a></h2>
        <p>My first repository on GitHub!</p>
        <span itemprop="programmingLanguage">Python</span>
        <a href="/octocat/Hello-World/stargazers">1,234</a>
        <span class="d-inline-block float-sm-right">250 stars today</span>
      </article>
    </body></html>
    """
    svc = GitHubTrendingService()
    repos = svc._parse_trending_html(sample_html, limit=5)
    assert len(repos) == 1
    assert repos[0].full_name == "octocat/Hello-World"
    assert repos[0].language == "Python"
    assert repos[0].stars == "1,234"
    assert "250 stars today" in repos[0].stars_today

    digest = svc.format_digest(repos, language="python")
    assert "octocat/Hello-World" in digest
    assert "GitHub Daily Trending (Python)" in digest


def test_booru_clamp_and_normalization() -> None:
    svc = BooruService()
    assert svc.clamp_count(0) == 1
    assert svc.clamp_count(5) == 5
    assert svc.clamp_count(99) == MAX_BOORU_COUNT == 10

    dan = svc._normalize_post(
        "danbooru",
        {"id": 42, "file_url": "https://cdn.donmai.us/sample.jpg", "tag_string": "1girl solo", "rating": "g"},
    )
    assert dan is not None
    assert dan.site == "danbooru"
    assert dan.file_url.endswith(".jpg")

    safe = svc._normalize_post(
        "safebooru",
        {"id": 77, "directory": "123", "image": "art.png", "tags": "landscape", "rating": "s"},
    )
    assert safe is not None
    assert safe.file_url == "https://safebooru.org/images/123/art.png"

    video_filtered = svc._normalize_post(
        "gelbooru",
        {"id": 99, "file_url": "https://img.gelbooru.com/clip.mp4", "tags": "animated"},
    )
    assert video_filtered is None


@pytest.mark.asyncio
async def test_inline_query_empty_and_calc(monkeypatch) -> None:
    from handlers import inline as inline_mod

    monkeypatch.setattr(inline_mod.db.settings, "get_bool", AsyncMock(return_value=True))

    iq_empty = SimpleNamespace(query="", answer=AsyncMock())
    await handle_inline_query(iq_empty)
    iq_empty.answer.assert_awaited_once()
    results_empty = iq_empty.answer.call_args.args[0]
    assert len(results_empty) >= 4

    iq_calc = SimpleNamespace(query="calc 15 * 4 + 2", answer=AsyncMock())
    await handle_inline_query(iq_calc)
    iq_calc.answer.assert_awaited_once()
    results_calc = iq_calc.answer.call_args.args[0]
    assert any("62" in r.title for r in results_calc)


@pytest.mark.asyncio
async def test_web_dashboard_auth_and_api(tmp_path, monkeypatch) -> None:
    db_file = tmp_path / "test_web.db"
    test_db = DatabaseManager(f"sqlite+aiosqlite:///{db_file.as_posix()}")
    await test_db.initialize()

    import web.app as web_app_mod

    monkeypatch.setattr(web_app_mod, "db", test_db)
    monkeypatch.setattr(settings, "web_admin_username", "admin")
    monkeypatch.setattr(settings, "web_admin_password", "secret123")

    try:
        app = create_web_app()
        client = TestClient(app)

        # Unauthenticated root redirects to /login
        r_unauth = client.get("/", follow_redirects=False)
        assert r_unauth.status_code == 302
        assert r_unauth.headers["location"] == "/login"

        # Unauthenticated API returns 401
        assert client.get("/api/stats").status_code == 401

        # Login with valid credentials
        r_login = client.post(
            "/login",
            data={"username": "admin", "password": "secret123"},
            follow_redirects=False,
        )
        assert r_login.status_code == 302
        assert r_login.headers["location"] == "/"

        # Dashboard loads
        r_dash = client.get("/")
        assert r_dash.status_code == 200
        assert "SuperBot Web Control" in r_dash.text

        # Toggle maintenance via API
        r_maint = client.post("/api/toggle-maintenance")
        assert r_maint.status_code == 200
        assert r_maint.json()["maintenance_mode"] is True

        # Toggle feature via API
        r_feat = client.post("/api/toggle-feature", json={"key": "feature_inline"})
        assert r_feat.status_code == 200
        assert r_feat.json()["enabled"] is False
    finally:
        await test_db.close()
