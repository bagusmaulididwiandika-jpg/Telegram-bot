from __future__ import annotations

import secrets

from sqladmin.authentication import AuthenticationBackend
from starlette.requests import Request

from config import settings


def verify_admin_credentials(username: str, password: str) -> bool:
    user_ok = secrets.compare_digest(username.strip(), settings.web_admin_username)
    pass_ok = secrets.compare_digest(password, settings.web_admin_password)
    return user_ok and pass_ok


class DashboardAuthBackend(AuthenticationBackend):
    """Session-based authentication backend shared by SQLAdmin and FastAPI routes."""

    async def login(self, request: Request) -> bool:
        form = await request.form()
        username = str(form.get("username") or "")
        password = str(form.get("password") or "")
        if verify_admin_credentials(username, password):
            request.session.update({"authenticated": True, "username": username.strip()})
            return True
        return False

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        return bool(request.session.get("authenticated"))
