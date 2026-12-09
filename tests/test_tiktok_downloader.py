from __future__ import annotations

import asyncio
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from handlers.downloader import common as dl_common
from handlers.downloader import tiktok as tt_handler
from services.downloader_service import DownloadResult, DownloaderService

dl_mod = importlib.import_module("services.downloader_service")


@pytest.mark.asyncio
async def test_tiktok_video_inspect_and_download_bypasses_403(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = DownloaderService()

    async def fake_validate(url: str) -> tuple[bool, str]:
        return True, ""

    monkeypatch.setattr(dl_mod, "validate_public_url", fake_validate)
    monkeypatch.setattr(dl_mod.storage_service, "create_job_dir", lambda prefix: tmp_path)

    tikwm_payload = {
        "code": 0,
        "data": {
            "title": "Cool TikTok Video",
            "duration": 15,
            "author": {"nickname": "creator1"},
            "cover": "https://cdn.example.com/cover.jpg",
            "hdplay": "https://cdn.example.com/hd.mp4",
            "play": "https://cdn.example.com/sd.mp4",
            "music": "https://cdn.example.com/music.mp3",
            "images": [],
        },
    }

    fetch_calls = 0

    async def fake_fetch(url: str, cookie_file=None, headers=None):
        nonlocal fetch_calls
        fetch_calls += 1
        return json.dumps(tikwm_payload), url

    monkeypatch.setattr(svc, "_fetch_text_safe", fake_fetch)

    async def fake_stream(stream_url: str, out_path: Path, emit, headers=None, cookie_file=None) -> int:
        assert stream_url == "https://cdn.example.com/hd.mp4"
        out_path.write_bytes(b"fake-mp4-bytes")
        return 14

    monkeypatch.setattr(svc, "_download_stream_to_file", fake_stream)

    info, err = await svc.inspect_url("https://vt.tiktok.com/ZSGd3x5XT/", platform_key="tiktok")
    assert err == ""
    assert info is not None
    assert info.platform == "TikTok"
    assert info.video_qualities == ["1080p", "720p"]
    assert info.audio_qualities == ["best"]
    assert info.has_images is False

    res, dl_err = await svc.download_media(
        "https://vt.tiktok.com/ZSGd3x5XT/", mode="video", quality="1080p", platform_key="tiktok"
    )
    assert dl_err == ""
    assert res is not None
    assert res.media_type == "video"
    assert res.file_path.exists()
    assert res.file_size == 14
    # Cached between inspect_url and download_media
    assert fetch_calls == 1


@pytest.mark.asyncio
async def test_tiktok_slideshow_inspect_images_and_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = DownloaderService()

    async def fake_validate(url: str) -> tuple[bool, str]:
        return True, ""

    monkeypatch.setattr(dl_mod, "validate_public_url", fake_validate)
    monkeypatch.setattr(dl_mod.storage_service, "create_job_dir", lambda prefix: tmp_path)

    tikwm_payload = {
        "code": 0,
        "data": {
            "title": "Slide Post",
            "author": {"nickname": "slider"},
            "images": [
                "https://cdn.example.com/1.jpg",
                "https://cdn.example.com/2.jpg",
                "https://cdn.example.com/3.jpg",
            ],
            "music": "https://cdn.example.com/slide_music.mp3",
        },
    }

    async def fake_fetch(url: str, cookie_file=None, headers=None):
        return json.dumps(tikwm_payload), url

    monkeypatch.setattr(svc, "_fetch_text_safe", fake_fetch)

    async def fake_download_images(image_urls, job_dir, platform, title, emit, cookie_file=None):
        paths = []
        for idx, _ in enumerate(image_urls, start=1):
            p = job_dir / f"slide_{idx:02d}.jpg"
            p.write_bytes(b"img")
            paths.append(p)
        return DownloadResult(
            file_path=paths[0],
            file_paths=paths,
            job_dir=job_dir,
            title=title,
            platform=platform,
            media_type="photo",
            file_size=9,
        )

    monkeypatch.setattr(svc, "_download_images_to_dir", fake_download_images)

    async def fake_stream(stream_url: str, out_path: Path, emit, headers=None, cookie_file=None) -> int:
        assert stream_url == "https://cdn.example.com/slide_music.mp3"
        out_path.write_bytes(b"mp3-data")
        return 8

    monkeypatch.setattr(svc, "_download_stream_to_file", fake_stream)

    info, err = await svc.inspect_url("https://vt.tiktok.com/ZSs3X5aWu/", platform_key="tiktok")
    assert err == ""
    assert info is not None
    assert info.has_images is True
    assert info.image_count == 3
    assert info.audio_qualities == ["best"]
    assert info.video_qualities == []

    # Slideshow download via image or video mode returns photos
    res_img, err_img = await svc.download_media(
        "https://vt.tiktok.com/ZSs3X5aWu/", mode="image", quality="best", platform_key="tiktok"
    )
    assert err_img == ""
    assert res_img is not None
    assert res_img.media_type == "photo"
    assert len(res_img.file_paths) == 3

    # Slideshow audio download works too
    res_aud, err_aud = await svc.download_media(
        "https://vt.tiktok.com/ZSs3X5aWu/", mode="audio", quality="best", platform_key="tiktok"
    )
    assert err_aud == ""
    assert res_aud is not None
    assert res_aud.media_type == "audio"
    assert res_aud.file_size == 8


@pytest.mark.asyncio
async def test_tiktok_tikwm_rate_limit_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    svc = DownloaderService()
    attempts = 0

    async def fake_sleep(_sec: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    async def fake_fetch(url: str, cookie_file=None, headers=None):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return json.dumps({"code": -1, "msg": "Free Api Limit: 1 request/second."}), url
        return (
            json.dumps(
                {
                    "code": 0,
                    "data": {
                        "title": "Retried Video",
                        "play": "/video/media/play/123.mp4",
                        "images": [],
                    },
                }
            ),
            url,
        )

    monkeypatch.setattr(svc, "_fetch_text_safe", fake_fetch)

    data = await svc._fetch_tiktok_tikwm("https://vt.tiktok.com/ZSGd3x5XT/")
    assert attempts == 2
    assert data is not None
    assert data["play"] == "https://www.tikwm.com/video/media/play/123.mp4"


@pytest.mark.asyncio
async def test_slideshow_media_group_fallback_sends_individually(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p1 = tmp_path / "slide_01.jpg"
    p2 = tmp_path / "slide_02.jpg"
    p1.write_bytes(b"1")
    p2.write_bytes(b"2")

    fake_result = DownloadResult(
        file_path=p1,
        file_paths=[p1, p2],
        job_dir=tmp_path,
        title="Slide",
        platform="TikTok",
        media_type="photo",
        file_size=2,
    )

    monkeypatch.setattr(
        dl_common.downloader_service,
        "download_media",
        AsyncMock(return_value=(fake_result, "")),
    )
    monkeypatch.setattr(dl_common.db.users, "increment_downloads", AsyncMock())
    monkeypatch.setattr(dl_common.db.stats, "log_download", AsyncMock())
    monkeypatch.setattr(dl_common.storage_service, "remove_dir_safe", lambda d: None)

    progress_msg = SimpleNamespace(edit_text=AsyncMock(), delete=AsyncMock())
    bot = SimpleNamespace(send_chat_action=AsyncMock())
    target_msg = SimpleNamespace(
        chat=SimpleNamespace(id=123),
        bot=bot,
        answer=AsyncMock(return_value=progress_msg),
        answer_media_group=AsyncMock(side_effect=RuntimeError("PHOTO_INVALID_DIMENSIONS")),
        answer_photo=AsyncMock(side_effect=[None, RuntimeError("bad photo")]),
        answer_document=AsyncMock(),
    )

    await tt_handler.handle_download(
        target_msg, user_id=1, url="https://vt.tiktok.com/ZSs3X5aWu/", mode="image", quality="best"
    )

    target_msg.answer_media_group.assert_awaited_once()
    assert target_msg.answer_photo.await_count == 2
    target_msg.answer_document.assert_awaited_once()
    progress_msg.delete.assert_awaited_once()
