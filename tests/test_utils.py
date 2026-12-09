from __future__ import annotations

from bot.utils import (
    escape_html,
    format_bytes,
    format_duration,
    parse_user_datetime,
    split_message,
    validate_public_url_sync,
    validate_timezone,
)
from handlers.calculator import convert_unit, safe_eval_math


def test_ssrf_url_validation() -> None:
    ok_local, _ = validate_public_url_sync("http://127.0.0.1:8080/admin", resolve_dns=False)
    assert ok_local is False

    ok_meta, _ = validate_public_url_sync("http://169.254.169.254/latest/meta-data", resolve_dns=False)
    assert ok_meta is False

    ok_priv, _ = validate_public_url_sync("http://192.168.1.10/status", resolve_dns=False)
    assert ok_priv is False

    ok_scheme, _ = validate_public_url_sync("file:///etc/passwd", resolve_dns=False)
    assert ok_scheme is False

    ok_public, _ = validate_public_url_sync("https://93.184.216.34/page", resolve_dns=False)
    assert ok_public is True


def test_safe_calculator_and_units() -> None:
    assert safe_eval_math("(2 + 3) * sqrt(16)") == 20.0
    assert round(convert_unit(100, "c", "f"), 2) == 212.0
    assert round(convert_unit(1, "km", "m"), 2) == 1000.0


def test_formatting_and_time_helpers() -> None:
    assert escape_html("<b>a</b>") == "&lt;b&gt;a&lt;/b&gt;"
    assert format_bytes(1024) == "1.00 KB"
    assert format_duration(3661) == "1h 1m 1s"
    assert validate_timezone("utc") == "UTC"
    assert parse_user_datetime("+10m", "UTC") is not None
    chunks = split_message("a\n" * 3000, max_len=1000)
    assert len(chunks) > 1
    assert all(len(c) <= 1000 for c in chunks)
