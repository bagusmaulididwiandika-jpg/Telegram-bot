from __future__ import annotations

import asyncio
import html
import ipaddress
import re
import socket
from datetime import datetime, timezone
from typing import Iterable
from urllib.parse import urlparse

import pytz

URL_REGEX = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "metadata.google.internal"}


def escape_html(text: object) -> str:
    return html.escape(str(text or ""), quote=True)


def extract_command_args(text: str | None) -> str:
    if not text:
        return ""
    parts = text.strip().split(maxsplit=1)
    return parts[1].strip() if len(parts) > 1 else ""


def extract_first_url(text: str | None) -> str | None:
    if not text:
        return None
    match = URL_REGEX.search(text)
    return match.group(0).rstrip(".,);]") if match else None


def split_message(text: str, max_len: int = 3900) -> list[str]:
    """Split long text cleanly on line boundaries for Telegram's 4096-char limit."""
    if len(text) <= max_len:
        return [text]
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in text.splitlines(keepends=True):
        if len(line) > max_len:
            if current:
                chunks.append("".join(current))
                current, current_len = [], 0
            for i in range(0, len(line), max_len):
                chunks.append(line[i : i + max_len])
            continue
        if current_len + len(line) > max_len:
            chunks.append("".join(current))
            current = [line]
            current_len = len(line)
        else:
            current.append(line)
            current_len += len(line)
    if current:
        chunks.append("".join(current))
    return chunks


def format_bytes(size_bytes: int | float | None) -> str:
    if size_bytes is None or size_bytes < 0:
        return "0 B"
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.2f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.2f} TB"


def format_duration(seconds: int | float | None) -> str:
    if not seconds or seconds < 0:
        return "0s"
    total = int(seconds)
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)


def is_ip_public(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_url_sync(url: str, resolve_dns: bool = True) -> tuple[bool, str]:
    """Validate URL scheme/host and reject private/loopback/link-local targets (SSRF protection)."""
    raw = (url or "").strip()
    if not raw:
        return False, "Empty URL."
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"}:
        return False, "Only http:// and https:// URLs are allowed."
    if not parsed.hostname:
        return False, "URL is missing a valid hostname."
    if parsed.username or parsed.password:
        return False, "Embedded credentials in URLs are not allowed."

    host = parsed.hostname.lower().strip(".")
    if host in BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        return False, "Local or internal hostnames are blocked."

    # Direct IP literal check
    try:
        ip_obj = ipaddress.ip_address(host)
        if not is_ip_public(str(ip_obj)):
            return False, "Private, loopback, or reserved IP addresses are blocked."
        return True, ""
    except ValueError:
        pass

    if "." not in host:
        return False, "Single-label internal hostnames are blocked."

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror:
            return False, "Domain name could not be resolved."
        if not infos:
            return False, "Domain resolved to no addresses."
        for info in infos:
            addr = info[4][0]
            if not is_ip_public(addr):
                return False, "Target resolves to a restricted network address."
    return True, ""


async def validate_public_url(url: str, resolve_dns: bool = True) -> tuple[bool, str]:
    return await asyncio.to_thread(validate_public_url_sync, url, resolve_dns)


def validate_timezone(tz_name: str) -> str | None:
    candidate = (tz_name or "").strip()
    if candidate in pytz.all_timezones_set:
        return candidate
    # Case-insensitive lookup
    lowered = candidate.lower()
    for tz in pytz.all_timezones:
        if tz.lower() == lowered:
            return tz
    return None


def parse_user_datetime(dt_str: str, tz_name: str = "UTC") -> datetime | None:
    """Parse common date/time formats into a UTC-aware datetime."""
    tz = pytz.timezone(validate_timezone(tz_name) or "UTC")
    text = dt_str.strip()
    now_local = datetime.now(tz)

    # Relative offset like +10m, +2h, +1d
    rel_match = re.fullmatch(r"\+?(\d+)\s*([smhdw])", text.lower())
    if rel_match:
        amount = int(rel_match.group(1))
        unit = rel_match.group(2)
        from datetime import timedelta

        delta_map = {
            "s": timedelta(seconds=amount),
            "m": timedelta(minutes=amount),
            "h": timedelta(hours=amount),
            "d": timedelta(days=amount),
            "w": timedelta(weeks=amount),
        }
        return (now_local + delta_map[unit]).astimezone(timezone.utc)

    # HH:MM -> next occurrence today or tomorrow
    time_match = re.fullmatch(r"(\d{1,2}):(\d{2})", text)
    if time_match:
        hour, minute = int(time_match.group(1)), int(time_match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            candidate = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate <= now_local:
                from datetime import timedelta

                candidate += timedelta(days=1)
            return candidate.astimezone(timezone.utc)

    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d-%m-%Y %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d"):
        try:
            naive = datetime.strptime(text, fmt)
            if fmt == "%Y-%m-%d":
                naive = naive.replace(hour=9, minute=0)
            localized = tz.localize(naive)
            return localized.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def chunked(items: Iterable, size: int) -> list[list]:
    buf: list = []
    result: list[list] = []
    for item in items:
        buf.append(item)
        if len(buf) >= size:
            result.append(buf)
            buf = []
    if buf:
        result.append(buf)
    return result


async def safe_edit_or_send(message, text: str, reply_markup=None) -> None:
    """Edit text if possible; if message is a media/photo message, delete and send new text."""
    if getattr(message, "photo", None) or getattr(message, "video", None) or getattr(message, "document", None):
        try:
            await message.delete()
        except Exception:
            pass
        await message.answer(text, reply_markup=reply_markup)
    else:
        await message.edit_text(text, reply_markup=reply_markup)
