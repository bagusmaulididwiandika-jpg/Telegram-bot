from __future__ import annotations

import platform
from pathlib import Path
from typing import Any

import psutil
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqladmin import Admin
from starlette.middleware.sessions import SessionMiddleware

from bot.database import db
from bot.loader import bot, get_uptime_seconds
from bot.logger import read_recent_errors
from bot.utils import format_bytes, format_duration
from config import settings
from jobs.scheduled_jobs import poll_github_trending_job
from web.admin_views import register_sqladmin_views
from web.auth import DashboardAuthBackend, verify_admin_credentials

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


class FeatureTogglePayload(BaseModel):
    key: str


class BroadcastPayload(BaseModel):
    message: str


class BanPayload(BaseModel):
    ban: bool
    reason: str = "Updated via Web Dashboard"


def _require_auth(request: Request) -> None:
    if not request.session.get("authenticated"):
        raise HTTPException(status_code=401, detail="Unauthorized")


def _collect_health() -> dict[str, Any]:
    cpu = psutil.cpu_percent(interval=0.05)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(str(settings.base_dir))
    return {
        "cpu": round(cpu, 1),
        "ram": round(mem.percent, 1),
        "disk_free": format_bytes(disk.free),
        "db_engine": "SQLite" if settings.is_sqlite else "PostgreSQL",
        "python": platform.python_version(),
    }


def create_web_app() -> FastAPI:
    fastapi_app = FastAPI(title="Telegram SuperBot Web Control", docs_url=None, redoc_url=None)
    fastapi_app.add_middleware(SessionMiddleware, secret_key=settings.web_secret_key)

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    auth_backend = DashboardAuthBackend(secret_key=settings.web_secret_key)
    admin = Admin(
        fastapi_app,
        db.engine,
        authentication_backend=auth_backend,
        title="SuperBot DB Admin",
        base_url="/admin",
    )
    register_sqladmin_views(admin)

    @fastapi_app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request) -> Any:
        if request.session.get("authenticated"):
            return RedirectResponse(url="/", status_code=302)
        return templates.TemplateResponse(request, "login.html", {"error": None})

    @fastapi_app.post("/login", response_class=HTMLResponse)
    async def login_submit(
        request: Request,
        username: str = Form(...),
        password: str = Form(...),
    ) -> Any:
        if verify_admin_credentials(username, password):
            request.session.update({"authenticated": True, "username": username.strip()})
            return RedirectResponse(url="/", status_code=302)
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": "Username atau password salah."},
            status_code=401,
        )

    @fastapi_app.get("/logout")
    async def logout(request: Request) -> RedirectResponse:
        request.session.clear()
        return RedirectResponse(url="/login", status_code=302)

    @fastapi_app.get("/", response_class=HTMLResponse)
    async def dashboard_page(request: Request) -> Any:
        if not request.session.get("authenticated"):
            return RedirectResponse(url="/login", status_code=302)

        stats = await db.stats.get_summary()
        maintenance = await db.settings.get_bool("maintenance_mode", default=False)
        all_settings = await db.settings.get_all()
        features = [
            {
                "key": key,
                "label": key.replace("feature_", "").replace("_", " ").title(),
                "enabled": val.strip().lower() in {"1", "true", "yes", "on"},
            }
            for key, val in sorted(all_settings.items())
            if key.startswith("feature_")
        ]
        return templates.TemplateResponse(
            request,
            "dashboard.html",
            {
                "stats": stats,
                "maintenance": maintenance,
                "features": features,
                "health": _collect_health(),
                "uptime": format_duration(get_uptime_seconds()),
                "logs": read_recent_errors(30),
            },
        )

    @fastapi_app.get("/api/stats")
    async def api_stats(request: Request) -> JSONResponse:
        _require_auth(request)
        stats = await db.stats.get_summary()
        maintenance = await db.settings.get_bool("maintenance_mode", default=False)
        return JSONResponse(
            {
                "stats": stats,
                "maintenance_mode": maintenance,
                "uptime": format_duration(get_uptime_seconds()),
                "health": _collect_health(),
            }
        )

    @fastapi_app.post("/api/toggle-maintenance")
    async def api_toggle_maintenance(request: Request) -> JSONResponse:
        _require_auth(request)
        current = await db.settings.get_bool("maintenance_mode", default=False)
        new_val = not current
        await db.settings.set("maintenance_mode", "true" if new_val else "false")
        return JSONResponse({"maintenance_mode": new_val})

    @fastapi_app.post("/api/toggle-feature")
    async def api_toggle_feature(request: Request, payload: FeatureTogglePayload) -> JSONResponse:
        _require_auth(request)
        if not payload.key.startswith("feature_"):
            raise HTTPException(status_code=400, detail="Invalid feature key")
        current = await db.settings.get_bool(payload.key, default=True)
        new_val = not current
        await db.settings.set(payload.key, "true" if new_val else "false")
        return JSONResponse({"key": payload.key, "enabled": new_val})

    @fastapi_app.post("/api/users/{user_id}/ban")
    async def api_ban_user(request: Request, user_id: int, payload: BanPayload) -> JSONResponse:
        _require_auth(request)
        ok = await db.users.set_ban_status(user_id, payload.ban, payload.reason)
        if not ok:
            return JSONResponse({"detail": f"User {user_id} tidak ditemukan."}, status_code=404)
        state_str = "dibanned" if payload.ban else "di-unban"
        return JSONResponse({"detail": f"User {user_id} berhasil {state_str}."})

    @fastapi_app.post("/api/broadcast")
    async def api_broadcast(request: Request, payload: BroadcastPayload) -> JSONResponse:
        _require_auth(request)
        if bot is None:
            return JSONResponse({"detail": "Bot instance tidak aktif.", "sent": 0}, status_code=503)
        user_ids = await db.users.list_active_user_ids()
        sent = 0
        for uid in user_ids:
            try:
                await bot.send_message(chat_id=uid, text=payload.message)
                sent += 1
            except Exception:
                continue
        return JSONResponse({"detail": f"Broadcast terkirim ke {sent}/{len(user_ids)} user.", "sent": sent})

    @fastapi_app.post("/api/github-trending/send")
    async def api_send_github_trending(request: Request) -> JSONResponse:
        _require_auth(request)
        sent = await poll_github_trending_job(force=True)
        return JSONResponse({"sent": sent})

    @fastapi_app.get("/api/logs")
    async def api_logs(request: Request) -> JSONResponse:
        _require_auth(request)
        return JSONResponse({"logs": read_recent_errors(40)})

    return fastapi_app


app = create_web_app()
