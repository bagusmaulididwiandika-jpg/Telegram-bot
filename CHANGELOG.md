# Changelog

All notable changes to **Telegram Super Bot** are documented in this file.

## [2.1.0] - 2026-12-11

### Added
- **Web Control Dashboard (`FastAPI` + `SQLAdmin`)**:
  - Installed `fastapi`, `uvicorn`, `sqladmin` (`aminalaee/sqladmin` on GitHub), `jinja2`, `itsdangerous`, and `python-multipart`.
  - Added `web/` package (`web/app.py`, `web/auth.py`, `web/admin_views.py`, `web/templates/login.html`, `web/templates/dashboard.html`).
  - Features session-authenticated dark-aesthetic web control panel at `/` for live bot stats, system health (CPU/RAM/disk), maintenance mode toggle, feature flag toggles, user ban/unban, broadcast messages, manual GitHub trending trigger, and error log viewer.
  - Mounted full `SQLAdmin` CRUD database panel at `/admin` covering all 13 database models.
  - Integrated `uvicorn.Server` directly into `main.py` lifecycle (configurable via `WEB_DASHBOARD_ENABLED`, `WEB_DASHBOARD_HOST`, `WEB_DASHBOARD_PORT`, `WEB_ADMIN_USERNAME`, `WEB_ADMIN_PASSWORD`, `WEB_SECRET_KEY`).

- **GitHub Daily Trending Notifications**:
  - Added `services/github_service.py` to fetch daily trending repositories from `github.com/trending` (with GitHub Search API fallback).
  - Added `GitHubSubscription` model in `database/models.py` and `GitHubRepository` in `database/repositories.py` (`db.github`).
  - Added `handlers/github_trending.py` (`/github`, `/trending`, and `tool:github` menu button in Tools) to toggle daily notifications, filter by programming language, or preview today's trending repos.
  - Scheduled `poll_github_trending_job` daily at `08:00 Asia/Jakarta` in `jobs/scheduled_jobs.py`.

- **Exclusive Admin Panel Feature — Booru Downloader (Max 10 Images)**:
  - Added `services/booru_service.py` supporting **Danbooru**, **Gelbooru**, **Safebooru**, and **Konachan**.
  - Added `🖼 Booru Downloader (Exclusif)` button in `admin_home_keyboard()` (`bot/keyboards.py`) and interactive flow in `handlers/admin.py` (`AdminStates.waiting_for_booru_tags`).
  - Supports selecting batch download count (`1`, `2`, `3`, `5`, `8`, `10` — strictly clamped to max 10) and sending results as a Telegram media group with automatic temp cleanup.

- **Telegram Inline Mode (`@bot <query>`)**:
  - Added `handlers/inline.py` and registered `inline.router` in `handlers/__init__.py` (toggleable via `feature_inline`).
  - Supports inline usage from any Telegram chat:
    - Empty query: quick usage guide
    - `calc <expr>` or math expressions: safe AST calculator
    - `weather <city>` / `cuaca <city>`: live weather report
    - `gh [lang]` / `trending [lang]`: today's GitHub trending repositories
    - `search <query>` or general text: web search results and quick text utilities
  - *Note*: Enable Inline Mode in `@BotFather` (`/setinline`) for your bot token so Telegram routes inline queries.

### Changed
- Updated `database/migrations.py` with default feature flags `feature_github_trending` and `feature_inline`.
- Updated `database/repositories.py` `StatsRepository.get_summary()` to include `active_github_subs`.
- Updated `config.py`, `.env.example`, and `requirements.txt` for web dashboard dependencies and configuration.
- Added automated unit tests in `tests/test_new_features.py`.
