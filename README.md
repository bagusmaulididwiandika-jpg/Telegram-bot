# Telegram Super Bot

A modular, asynchronous, production-ready all-in-one Telegram Super Bot built with **Python 3.11+**, **aiogram 3.x**, **Async SQLAlchemy 2.0** (SQLite default + optional PostgreSQL), **APScheduler**, **yt-dlp**, **Open-Meteo**, and multi-provider AI (**Google Gemini** & **OpenAI-compatible**).

## Features

- **Media Downloader**: Public video/audio downloads from YouTube, TikTok, Instagram, Facebook, Twitter/X, Pinterest, Reddit, and direct media URLs via `yt-dlp`, with MP3/MP4 quality menus, live progress updates, size limits, and automatic temp cleanup.
- **Weather & Forecasts**: Open-Meteo geocoding + current weather, 24-hour outlook, 7-day forecast, humidity, wind, rain probability, and sunrise/sunset with TTL caching.
- **Scheduler & Reminders**: Persistent one-time, daily, weekly, monthly, birthday reminders, and scheduled announcements backed by APScheduler + SQLite/PostgreSQL.
- **AI Assistant**: Contextual chat, Q&A, summarization, rewriting, translation, and code explanation using Gemini or OpenAI-compatible APIs (gracefully disabled if no keys are configured).
- **Web Scraper, Search, RSS & Monitoring**: SSRF-protected HTML/metadata/Open Graph scraper, HTTP status checker, configurable web search, RSS feed subscriptions, and website uptime/change alerts.
- **Admin Dashboard**: Telegram inline admin panel with live bot stats, CPU/RAM/disk/uptime health, user ban/unban, feature toggles, maintenance mode, broadcasts, error log viewer, and DB backup/restore.
- **User Management & Notes**: Auto-registration, usage stats, language & timezone preferences, and personal notes with search.
- **Productivity & Community**: Safe AST calculator & unit converter, QR code generator, URL shortener, file/image/PDF converter, text utilities, mini-games with leaderboard, group moderation & anti-spam, and channel autoposting.

## Quick Start (Ubuntu / Debian VPS)

```bash
cd telegram-superbot
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and set at least:
- `BOT_TOKEN` — From `@BotFather`
- `ADMIN_IDS` — Your numeric Telegram user ID (comma-separated for multiple admins)

Run the bot:

```bash
python main.py
```

Optional system package for MP3 extraction and 1080p stream merging:

```bash
sudo apt update && sudo apt install -y ffmpeg
```

## Running as a systemd Service (VPS Production)

Create `/etc/systemd/system/telegram-superbot.service`:

```ini
[Unit]
Description=Telegram Super Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/telegram-superbot
ExecStart=/opt/telegram-superbot/.venv/bin/python main.py
Restart=always
RestartSec=5
EnvironmentFile=/opt/telegram-superbot/.env

[Install]
WantedBy=multi-user.target
```

Enable and start:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now telegram-superbot
sudo journalctl -u telegram-superbot -f
```

## Running Tests

```bash
pytest -v
```

## License

MIT License — see `LICENSE`.
