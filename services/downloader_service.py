from __future__ import annotations

import asyncio
import http.cookiejar
import json
import mimetypes
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable
from urllib.parse import quote, urlparse

import httpx
import yt_dlp
from bs4 import BeautifulSoup

from bot.logger import logger
from bot.utils import format_bytes, validate_public_url
from config import settings
from services.storage_service import storage_service


ProgressCallback = Callable[[str], Awaitable[None]]

SUPPORTED_PLATFORMS = {
    "youtube.com": ("youtube", "YouTube"),
    "youtu.be": ("youtube", "YouTube"),
    "tiktok.com": ("tiktok", "TikTok"),
    "vt.tiktok.com": ("tiktok", "TikTok"),
    "vm.tiktok.com": ("tiktok", "TikTok"),
    "instagram.com": ("instagram", "Instagram"),
    "facebook.com": ("facebook", "Facebook"),
    "fb.watch": ("facebook", "Facebook"),
    "twitter.com": ("twitter", "Twitter/X"),
    "x.com": ("twitter", "Twitter/X"),
    "pinterest.com": ("pinterest", "Pinterest"),
    "pin.it": ("pinterest", "Pinterest"),
    "reddit.com": ("reddit", "Reddit"),
    "redd.it": ("reddit", "Reddit"),
}

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
DIRECT_MEDIA_EXTENSIONS = (
    ".mp4",
    ".mp3",
    ".m4a",
    ".webm",
    ".ogg",
    ".wav",
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
    ".pdf",
)


@dataclass
class MediaInfo:
    title: str
    platform: str
    duration: int | None
    uploader: str | None
    thumbnail: str | None
    video_qualities: list[str]
    audio_qualities: list[str]
    is_direct: bool = False
    has_images: bool = False
    image_count: int = 0


@dataclass
class DownloadResult:
    file_path: Path
    job_dir: Path
    title: str
    platform: str
    media_type: str  # video | audio | photo | document
    file_size: int
    file_paths: list[Path] = field(default_factory=list)


def detect_platform_key(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for domain, (key, _) in SUPPORTED_PLATFORMS.items():
        if host == domain or host.endswith("." + domain):
            return key
    return "other"


def detect_platform(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for domain, (_, label) in SUPPORTED_PLATFORMS.items():
        if host == domain or host.endswith("." + domain):
            return label
    return "Direct / Web Media"


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def _load_httpx_cookies(cookie_file: Path | None) -> httpx.Cookies | None:
    if not cookie_file or not cookie_file.is_file():
        return None
    try:
        jar = http.cookiejar.MozillaCookieJar(str(cookie_file))
        jar.load(ignore_discard=True, ignore_expires=True)
        cookies = httpx.Cookies()
        for c in jar:
            cookies.set(c.name, c.value, domain=c.domain, path=c.path)
        return cookies
    except Exception as exc:
        logger.warning("Failed loading cookies from %s: %s", cookie_file, exc)
        return None


def _normalize_tikwm_url(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if s.startswith("/"):
        return f"https://www.tikwm.com{s}"
    if s.startswith("http://") or s.startswith("https://"):
        return s
    return None


class DownloaderService:
    """Public media & image downloader powered by yt-dlp and SSRF-safe HTTP streaming."""

    def __init__(self) -> None:
        self._tikwm_lock = asyncio.Lock()
        self._tikwm_last_call = 0.0
        self._tikwm_cache: dict[str, tuple[float, dict]] = {}

    def get_cookie_file(self, platform_key: str) -> Path | None:
        """Resolve cookie file for a platform (Instagram intentionally excluded)."""
        return settings.get_cookie_path(platform_key)

    def _base_ydl_opts(self, cookie_file: Path | None = None, platform_key: str | None = None) -> dict:
        opts: dict = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "geo_bypass": False,
            "socket_timeout": settings.http_timeout_seconds,
            "retries": 2,
            "restrictfilenames": True,
            "http_headers": {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
            },
        }
        if platform_key == "tiktok":
            opts["http_headers"]["Referer"] = "https://www.tiktok.com/"
        if cookie_file is not None:
            opts["cookiefile"] = str(cookie_file)
        return opts

    async def _fetch_tiktok_tikwm(self, url: str) -> dict | None:
        """Fetch TikTok video/slideshow metadata via tikwm with caching and rate-limit spacing."""
        now = time.monotonic()
        cached = self._tikwm_cache.get(url)
        if cached and (now - cached[0]) < 120.0:
            return cached[1]

        api_url = f"https://www.tikwm.com/api/?url={quote(url, safe='')}&hd=1"
        try:
            async with self._tikwm_lock:
                # Re-check cache inside lock in case another coroutine just populated it
                cached = self._tikwm_cache.get(url)
                if cached and (time.monotonic() - cached[0]) < 120.0:
                    return cached[1]

                elapsed = time.monotonic() - self._tikwm_last_call
                if elapsed < 1.1:
                    await asyncio.sleep(1.1 - elapsed)

                raw_json, _ = await self._fetch_text_safe(api_url)
                self._tikwm_last_call = time.monotonic()
                payload = json.loads(raw_json)

                if payload.get("code") == -1:
                    await asyncio.sleep(1.2)
                    raw_json, _ = await self._fetch_text_safe(api_url)
                    self._tikwm_last_call = time.monotonic()
                    payload = json.loads(raw_json)

            if payload.get("code") != 0:
                return None
            data = payload.get("data")
            if not isinstance(data, dict) or not data:
                return None

            images = [
                norm
                for img in (data.get("images") or [])
                if (norm := _normalize_tikwm_url(img)) is not None
            ]
            author = data.get("author") or {}
            uploader = author.get("nickname") or author.get("unique_id")
            duration_raw = data.get("duration")
            duration = int(duration_raw) if isinstance(duration_raw, (int, float)) and duration_raw > 0 else None

            normalized = {
                "title": str(data.get("title") or ("TikTok Photo Slide" if images else "TikTok Video"))[:120],
                "uploader": str(uploader) if uploader else None,
                "duration": duration,
                "thumbnail": images[0] if images else (_normalize_tikwm_url(data.get("cover")) or _normalize_tikwm_url(data.get("origin_cover"))),
                "images": images,
                "hdplay": _normalize_tikwm_url(data.get("hdplay")),
                "play": _normalize_tikwm_url(data.get("play")),
                "wmplay": _normalize_tikwm_url(data.get("wmplay")),
                "music": _normalize_tikwm_url(data.get("music")),
            }
            self._tikwm_cache[url] = (time.monotonic(), normalized)
            if len(self._tikwm_cache) > 100:
                oldest = next(iter(self._tikwm_cache))
                self._tikwm_cache.pop(oldest, None)
            return normalized
        except Exception as exc:
            logger.debug("tikwm extraction failed for %s: %s", url, exc)
            return None

    async def _fetch_text_safe(
        self,
        url: str,
        cookie_file: Path | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[str, str]:
        """Fetch HTML/JSON safely with SSRF validation across redirects."""
        current_url = url
        req_headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            **(headers or {}),
        }
        cookies = _load_httpx_cookies(cookie_file)
        async with httpx.AsyncClient(
            timeout=settings.http_timeout_seconds,
            follow_redirects=False,
            headers=req_headers,
            cookies=cookies,
        ) as client:
            for _ in range(5):
                ok, err = await validate_public_url(current_url)
                if not ok:
                    raise ValueError(err)
                resp = await client.get(current_url)
                if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                    current_url = httpx.URL(current_url).join(resp.headers["location"]).human_repr()
                    continue
                resp.raise_for_status()
                return resp.text, current_url
        raise ValueError("Too many redirects.")

    async def _extract_tiktok_photos(
        self, url: str, cookie_file: Path | None = None
    ) -> tuple[list[str], str, str | None, str | None]:
        """Extract TikTok photo slideshow URLs, title, uploader, and optional music URL."""
        # 1) Try tikwm public API first (handles vt.tiktok.com, /photo/, and imagePost)
        tik_data = await self._fetch_tiktok_tikwm(url)
        if tik_data and tik_data["images"]:
            return (
                tik_data["images"],
                tik_data["title"] or "TikTok Photo Slide",
                tik_data["uploader"],
                tik_data["music"],
            )

        # 2) Fallback: parse TikTok HTML __UNIVERSAL_DATA_FOR_REHYDRATION__ (with optional cookies)
        try:
            html, _ = await self._fetch_text_safe(
                url,
                cookie_file=cookie_file,
                headers={"Referer": "https://www.tiktok.com/"},
            )
            soup = BeautifulSoup(html, "lxml")
            script = soup.find("script", id="__UNIVERSAL_DATA_FOR_REHYDRATION__")
            if script and script.string:
                data = json.loads(script.string)
                default_scope = data.get("__DEFAULT_SCOPE__", {})
                item = (
                    default_scope.get("webapp.video-detail", {})
                    .get("itemInfo", {})
                    .get("itemStruct", {})
                )
                image_post = item.get("imagePost") or {}
                raw_images = image_post.get("images") or []
                images: list[str] = []
                for entry in raw_images:
                    urls = (entry.get("imageURL") or {}).get("urlList") or []
                    if urls:
                        images.append(urls[0])
                if images:
                    title = str(item.get("desc") or "TikTok Photo Slide")[:120]
                    author = (item.get("author") or {}).get("nickname")
                    music_url = (item.get("music") or {}).get("playUrl")
                    return images, title, author, music_url
        except Exception as exc:
            logger.debug("TikTok HTML photo extraction failed for %s: %s", url, exc)

        return [], "", None, None

    async def _extract_instagram_photos(self, url: str) -> tuple[list[str], str, str | None]:
        """Extract Instagram image/carousel URLs without cookies via public embed/og tags."""
        parsed = urlparse(url)
        clean_path = parsed.path.rstrip("/")
        embed_url = f"https://www.instagram.com{clean_path}/embed/captioned/" if clean_path else url

        images: list[str] = []
        title = "Instagram Photo"
        uploader: str | None = None

        for target in (embed_url, url):
            try:
                html, _ = await self._fetch_text_safe(target, cookie_file=None)
                soup = BeautifulSoup(html, "lxml")

                # Check og:title / og:image
                og_title = soup.find("meta", property="og:title")
                if og_title and og_title.get("content"):
                    title = str(og_title["content"])[:120]

                # Carousel/embed images often appear as EmbeddedMediaImage or display_url in script
                for match in re.findall(r'"display_url"\s*:\s*"(https:[^"]+)"', html):
                    decoded = match.replace("\\u0026", "&").replace("\\/", "/")
                    if decoded not in images:
                        images.append(decoded)

                if not images:
                    for img in soup.select("img.EmbeddedMediaImage, img[src*='cdninstagram'], img[src*='fbcdn']"):
                        src = img.get("src")
                        if src and src.startswith("http") and src not in images:
                            images.append(src)

                if not images:
                    og_img = soup.find("meta", property="og:image")
                    if og_img and og_img.get("content"):
                        images.append(str(og_img["content"]))

                if images:
                    return images, title, uploader
            except Exception as exc:
                logger.debug("Instagram photo extraction attempt failed (%s): %s", target, exc)

        return [], title, uploader

    async def _extract_og_image(
        self, url: str, cookie_file: Path | None = None
    ) -> tuple[list[str], str]:
        """Generic og:image fallback for image-only posts (e.g., Pinterest/Twitter/Reddit)."""
        try:
            html, _ = await self._fetch_text_safe(url, cookie_file=cookie_file)
            soup = BeautifulSoup(html, "lxml")
            og_img = soup.find("meta", property="og:image") or soup.find("meta", attrs={"name": "twitter:image"})
            og_title = soup.find("meta", property="og:title") or soup.find("title")
            title = (
                str(og_title.get("content") if og_title and og_title.has_attr("content") else (og_title.text if og_title else ""))
                or "Web Image"
            )[:120]
            if og_img and og_img.get("content"):
                img_url = str(og_img["content"]).strip()
                if img_url.startswith("http"):
                    return [img_url], title
        except Exception as exc:
            logger.debug("Generic og:image extraction failed for %s: %s", url, exc)
        return [], "Web Image"

    async def inspect_url(self, url: str, platform_key: str | None = None) -> tuple[MediaInfo | None, str]:
        ok, err = await validate_public_url(url)
        if not ok:
            return None, err

        key = platform_key or detect_platform_key(url)
        platform = detect_platform(url)
        cookie_file = self.get_cookie_file(key)

        # Direct media link check (common extensions)
        path_lower = urlparse(url).path.lower()
        if any(path_lower.endswith(ext) for ext in DIRECT_MEDIA_EXTENSIONS):
            is_img = any(path_lower.endswith(ext) for ext in IMAGE_EXTENSIONS)
            return (
                MediaInfo(
                    title=Path(path_lower).name or "Direct Media",
                    platform="Direct URL",
                    duration=None,
                    uploader=None,
                    thumbnail=None,
                    video_qualities=["best"] if path_lower.endswith((".mp4", ".webm")) else [],
                    audio_qualities=["192"] if path_lower.endswith((".mp3", ".m4a", ".ogg", ".wav")) else [],
                    is_direct=True,
                    has_images=is_img,
                    image_count=1 if is_img else 0,
                ),
                "",
            )

        # TikTok fast path (handles both videos and photo slides without 403)
        if key == "tiktok":
            tik_data = await self._fetch_tiktok_tikwm(url)
            if tik_data:
                if tik_data["images"]:
                    return (
                        MediaInfo(
                            title=tik_data["title"],
                            platform="TikTok",
                            duration=None,
                            uploader=tik_data["uploader"],
                            thumbnail=tik_data["thumbnail"],
                            video_qualities=[],
                            audio_qualities=["best"] if tik_data["music"] else [],
                            is_direct=False,
                            has_images=True,
                            image_count=len(tik_data["images"]),
                        ),
                        "",
                    )
                if tik_data["hdplay"] or tik_data["play"] or tik_data["wmplay"]:
                    qualities: list[str] = []
                    if tik_data["hdplay"]:
                        qualities.append("1080p")
                    if tik_data["play"]:
                        qualities.append("720p")
                    if not qualities:
                        qualities.append("best")
                    return (
                        MediaInfo(
                            title=tik_data["title"],
                            platform="TikTok",
                            duration=tik_data["duration"],
                            uploader=tik_data["uploader"],
                            thumbnail=tik_data["thumbnail"],
                            video_qualities=qualities,
                            audio_qualities=["best"] if tik_data["music"] else [],
                            is_direct=False,
                        ),
                        "",
                    )

        def _extract() -> MediaInfo:
            opts = self._base_ydl_opts(cookie_file, platform_key=key)
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
                if not info:
                    raise ValueError("No media information found.")
                formats = info.get("formats") or []
                heights: set[int] = set()
                for f in formats:
                    h = f.get("height")
                    vcodec = f.get("vcodec")
                    if h and vcodec and vcodec != "none":
                        heights.add(int(h))
                sorted_h = [f"{h}p" for h in sorted(heights, reverse=True) if h in {1080, 720, 480, 360, 240}]
                if not sorted_h and heights:
                    sorted_h = ["best"]
                return MediaInfo(
                    title=str(info.get("title") or "Untitled Media")[:120],
                    platform=str(info.get("extractor_key") or platform),
                    duration=info.get("duration"),
                    uploader=info.get("uploader"),
                    thumbnail=info.get("thumbnail"),
                    video_qualities=sorted_h[:4],
                    audio_qualities=["320", "192", "128"] if has_ffmpeg() else ["best"],
                    is_direct=False,
                )

        try:
            media_info = await asyncio.to_thread(_extract)
            # If yt-dlp returned no video formats (e.g., TikTok slide via short URL), check TikTok photos
            if key == "tiktok" and not media_info.video_qualities:
                images, title, uploader, music_url = await self._extract_tiktok_photos(url, cookie_file)
                if images:
                    media_info.has_images = True
                    media_info.image_count = len(images)
                    media_info.title = title or media_info.title
                    media_info.uploader = uploader or media_info.uploader
                    if not music_url and not media_info.audio_qualities:
                        media_info.audio_qualities = []
            return media_info, ""
        except yt_dlp.utils.DownloadError as exc:
            # Try photo/image fallbacks before failing
            if key == "tiktok":
                images, title, uploader, music_url = await self._extract_tiktok_photos(url, cookie_file)
                if images:
                    return (
                        MediaInfo(
                            title=title,
                            platform="TikTok",
                            duration=None,
                            uploader=uploader,
                            thumbnail=images[0],
                            video_qualities=[],
                            audio_qualities=["best"] if music_url else [],
                            has_images=True,
                            image_count=len(images),
                        ),
                        "",
                    )
            elif key == "instagram":
                images, title, uploader = await self._extract_instagram_photos(url)
                if images:
                    return (
                        MediaInfo(
                            title=title,
                            platform="Instagram",
                            duration=None,
                            uploader=uploader,
                            thumbnail=images[0],
                            video_qualities=[],
                            audio_qualities=[],
                            has_images=True,
                            image_count=len(images),
                        ),
                        "",
                    )
            elif key in {"pinterest", "twitter", "reddit"}:
                images, title = await self._extract_og_image(url, cookie_file)
                if images:
                    return (
                        MediaInfo(
                            title=title,
                            platform=platform,
                            duration=None,
                            uploader=None,
                            thumbnail=images[0],
                            video_qualities=[],
                            audio_qualities=[],
                            has_images=True,
                            image_count=len(images),
                        ),
                        "",
                    )

            msg = str(exc)
            lowered = msg.lower()
            if "private" in lowered or "login" in lowered or "sign in" in lowered or "cookies" in lowered:
                if key == "instagram":
                    return None, "This Instagram media is private or unavailable without login."
                return (
                    None,
                    f"This {platform} media requires login/cookies. Add cookies/{key}.txt to use authenticated cookies.",
                )
            if "drm" in lowered:
                return None, "DRM-protected content cannot be downloaded."
            return None, "Unable to extract public media from this link. Ensure it is a valid public media URL."
        except Exception as exc:
            logger.warning("Inspect URL error for %s: %s", url, exc)
            return None, f"Failed to inspect link: {exc}"

    async def _download_stream_to_file(
        self,
        stream_url: str,
        out_path: Path,
        emit: Callable[[str], Awaitable[None]],
        headers: dict[str, str] | None = None,
        cookie_file: Path | None = None,
    ) -> int:
        """Stream a remote media file to disk with SSRF checks and size limit enforcement."""
        req_headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            **(headers or {}),
        }
        cookies = _load_httpx_cookies(cookie_file)
        current_url = stream_url
        async with httpx.AsyncClient(
            timeout=settings.http_timeout_seconds,
            follow_redirects=False,
            headers=req_headers,
            cookies=cookies,
        ) as client:
            for _ in range(5):
                ok, err = await validate_public_url(current_url)
                if not ok:
                    raise ValueError(err)
                async with client.stream("GET", current_url) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                        current_url = httpx.URL(current_url).join(resp.headers["location"]).human_repr()
                        continue
                    resp.raise_for_status()
                    content_len = resp.headers.get("content-length")
                    if content_len and content_len.isdigit() and int(content_len) > settings.max_download_size_bytes:
                        raise ValueError(
                            f"Remote file exceeds {settings.max_download_size_mb} MB limit."
                        )
                    downloaded = 0
                    last_report = 0.0
                    total = int(content_len) if content_len and content_len.isdigit() else 0
                    with out_path.open("wb") as fh:
                        async for chunk in resp.aiter_bytes(chunk_size=65536):
                            downloaded += len(chunk)
                            if downloaded > settings.max_download_size_bytes:
                                raise ValueError(
                                    f"Download aborted: exceeded {settings.max_download_size_mb} MB limit."
                                )
                            fh.write(chunk)
                            now = time.monotonic()
                            if now - last_report >= 2.0:
                                last_report = now
                                pct = f"{(downloaded / total * 100):.0f}%" if total else format_bytes(downloaded)
                                await emit(f"Downloading media... {pct}")
                    return downloaded
        raise ValueError("Too many redirects.")

    async def _download_images_to_dir(
        self,
        image_urls: list[str],
        job_dir: Path,
        platform: str,
        title: str,
        emit: Callable[[str], Awaitable[None]],
        cookie_file: Path | None = None,
    ) -> DownloadResult:
        cookies = _load_httpx_cookies(cookie_file)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        }
        if platform == "TikTok":
            headers["Referer"] = "https://www.tiktok.com/"
        downloaded_paths: list[Path] = []
        total_size = 0

        async with httpx.AsyncClient(
            timeout=settings.http_timeout_seconds,
            follow_redirects=False,
            headers=headers,
            cookies=cookies,
        ) as client:
            for idx, img_url in enumerate(image_urls, start=1):
                await emit(f"Downloading image {idx}/{len(image_urls)}...")
                for attempt in range(2):
                    try:
                        current_url = img_url
                        for _ in range(5):
                            ok, err = await validate_public_url(current_url)
                            if not ok:
                                raise ValueError(err)
                            async with client.stream("GET", current_url) as resp:
                                if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                                    current_url = httpx.URL(current_url).join(resp.headers["location"]).human_repr()
                                    continue
                                resp.raise_for_status()
                                ctype = (resp.headers.get("content-type") or "").split(";")[0].strip()
                                ext = mimetypes.guess_extension(ctype) or Path(urlparse(current_url).path).suffix or ".jpg"
                                if ext.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                                    ext = ".jpg"
                                out_path = job_dir / f"slide_{idx:02d}{ext}"
                                with out_path.open("wb") as fh:
                                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                                        total_size += len(chunk)
                                        if total_size > settings.max_download_size_bytes:
                                            raise ValueError(
                                                f"Total image size exceeds the {settings.max_download_size_mb} MB limit."
                                            )
                                        fh.write(chunk)
                                downloaded_paths.append(out_path)
                                break
                        break
                    except ValueError:
                        raise
                    except Exception as exc:
                        if attempt == 0:
                            await asyncio.sleep(0.5)
                            continue
                        logger.warning("Skipping image %d/%d (%s): %s", idx, len(image_urls), img_url, exc)

        if not downloaded_paths:
            raise ValueError("No images could be downloaded.")

        return DownloadResult(
            file_path=downloaded_paths[0],
            file_paths=downloaded_paths,
            job_dir=job_dir,
            title=title[:120],
            platform=platform,
            media_type="photo",
            file_size=total_size,
        )

    async def download_media(
        self,
        url: str,
        mode: str = "video",
        quality: str = "720p",
        progress_cb: ProgressCallback | None = None,
        platform_key: str | None = None,
    ) -> tuple[DownloadResult | None, str]:
        ok, err = await validate_public_url(url)
        if not ok:
            return None, err

        job_dir = storage_service.create_job_dir("dl")
        key = platform_key or detect_platform_key(url)
        platform = detect_platform(url)
        cookie_file = self.get_cookie_file(key)
        loop = asyncio.get_running_loop()
        last_report = 0.0

        async def _emit(msg: str) -> None:
            if progress_cb:
                try:
                    await progress_cb(msg)
                except Exception:
                    pass

        # Direct HTTP stream download
        path_lower = urlparse(url).path.lower()
        if any(path_lower.endswith(ext) for ext in DIRECT_MEDIA_EXTENSIONS):
            try:
                result = await self._download_direct(url, job_dir, _emit)
                return result, ""
            except Exception as exc:
                storage_service.remove_dir_safe(job_dir)
                return None, f"Direct download failed: {exc}"

        # TikTok fast path (handles video, audio, and photo slides without 403)
        if key == "tiktok":
            tik_data = await self._fetch_tiktok_tikwm(url)
            if tik_data:
                tik_headers = {"Referer": "https://www.tiktok.com/"}
                if tik_data["images"]:
                    try:
                        if mode == "audio" and tik_data["music"]:
                            await _emit("Downloading TikTok slide audio...")
                            out_path = job_dir / "tiktok_audio.mp3"
                            size = await self._download_stream_to_file(
                                tik_data["music"], out_path, _emit, headers=tik_headers
                            )
                            return (
                                DownloadResult(
                                    file_path=out_path,
                                    file_paths=[out_path],
                                    job_dir=job_dir,
                                    title=tik_data["title"],
                                    platform="TikTok",
                                    media_type="audio",
                                    file_size=size,
                                ),
                                "",
                            )
                        if mode != "audio":
                            result = await self._download_images_to_dir(
                                tik_data["images"],
                                job_dir,
                                "TikTok",
                                tik_data["title"],
                                _emit,
                                cookie_file=cookie_file,
                            )
                            return result, ""
                    except Exception as exc:
                        storage_service.remove_dir_safe(job_dir)
                        return None, f"TikTok slide download failed: {exc}"
                else:
                    if mode == "audio" and tik_data["music"]:
                        try:
                            await _emit("Downloading TikTok audio...")
                            out_path = job_dir / "tiktok_audio.mp3"
                            size = await self._download_stream_to_file(
                                tik_data["music"], out_path, _emit, headers=tik_headers
                            )
                            return (
                                DownloadResult(
                                    file_path=out_path,
                                    file_paths=[out_path],
                                    job_dir=job_dir,
                                    title=tik_data["title"],
                                    platform="TikTok",
                                    media_type="audio",
                                    file_size=size,
                                ),
                                "",
                            )
                        except ValueError as exc:
                            storage_service.remove_dir_safe(job_dir)
                            return None, f"Download failed: {exc}"
                        except Exception as exc:
                            logger.debug("tikwm audio stream failed for %s, falling back to yt-dlp: %s", url, exc)
                    elif mode == "video":
                        if quality in {"1080p", "best"}:
                            candidates = [tik_data["hdplay"], tik_data["play"], tik_data["wmplay"]]
                        else:
                            candidates = [tik_data["play"], tik_data["hdplay"], tik_data["wmplay"]]
                        for cand in candidates:
                            if not cand:
                                continue
                            try:
                                await _emit("Downloading TikTok video...")
                                out_path = job_dir / "tiktok_video.mp4"
                                size = await self._download_stream_to_file(
                                    cand, out_path, _emit, headers=tik_headers
                                )
                                return (
                                    DownloadResult(
                                        file_path=out_path,
                                        file_paths=[out_path],
                                        job_dir=job_dir,
                                        title=tik_data["title"],
                                        platform="TikTok",
                                        media_type="video",
                                        file_size=size,
                                    ),
                                    "",
                                )
                            except ValueError as exc:
                                storage_service.remove_dir_safe(job_dir)
                                return None, f"Download failed: {exc}"
                            except Exception as exc:
                                logger.debug("tikwm video stream candidate failed for %s: %s", url, exc)

        # Image / Slide download mode
        if mode == "image" or (key == "tiktok" and "/photo/" in path_lower and mode != "audio"):
            try:
                if key == "tiktok":
                    images, title, _, music_url = await self._extract_tiktok_photos(url, cookie_file)
                    if images:
                        result = await self._download_images_to_dir(
                            images, job_dir, "TikTok", title, _emit, cookie_file=cookie_file
                        )
                        return result, ""
                    if mode == "image":
                        raise ValueError("No images found in this TikTok post.")
                elif key == "instagram":
                    images, title, _ = await self._extract_instagram_photos(url)
                    if images:
                        result = await self._download_images_to_dir(
                            images, job_dir, "Instagram", title, _emit, cookie_file=None
                        )
                        return result, ""
                    raise ValueError("No images found in this Instagram post.")
                else:
                    images, title = await self._extract_og_image(url, cookie_file)
                    if images:
                        result = await self._download_images_to_dir(
                            images, job_dir, platform, title, _emit, cookie_file=cookie_file
                        )
                        return result, ""
                    raise ValueError("No downloadable images found on this link.")
            except Exception as exc:
                storage_service.remove_dir_safe(job_dir)
                return None, f"Image download failed: {exc}"

        def _progress_hook(d: dict) -> None:
            nonlocal last_report
            if d.get("status") != "downloading" or not progress_cb:
                return
            now = time.monotonic()
            if now - last_report < 2.0:
                return
            last_report = now
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            if total > settings.max_download_size_bytes:
                raise ValueError(
                    f"File exceeds the {settings.max_download_size_mb} MB limit ({format_bytes(total)})."
                )
            pct = f"{(downloaded / total * 100):.0f}%" if total else format_bytes(downloaded)
            asyncio.run_coroutine_threadsafe(_emit(f"Downloading media... {pct}"), loop)

        def _run_ydl() -> DownloadResult:
            opts = self._base_ydl_opts(cookie_file, platform_key=key)
            opts["outtmpl"] = str(job_dir / "%(title).80s.%(ext)s")
            opts["max_filesize"] = settings.max_download_size_bytes
            opts["progress_hooks"] = [_progress_hook]

            if mode == "audio":
                opts["format"] = "bestaudio/best"
                if has_ffmpeg():
                    bitrate = quality if quality.isdigit() else "192"
                    opts["postprocessors"] = [
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": "mp3",
                            "preferredquality": bitrate,
                        }
                    ]
            else:
                height = quality.rstrip("p") if quality.endswith("p") else ""
                if height.isdigit():
                    if has_ffmpeg():
                        opts["format"] = (
                            f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                            f"best[height<={height}][ext=mp4]/best[height<={height}]/best"
                        )
                        opts["merge_output_format"] = "mp4"
                    else:
                        opts["format"] = f"best[height<={height}][ext=mp4]/best[height<={height}]/best"
                else:
                    opts["format"] = "best[ext=mp4]/best"

            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                files = [p for p in job_dir.iterdir() if p.is_file()]
                if not files:
                    raise ValueError("Download produced no output file (possibly exceeded size limit).")
                target = max(files, key=lambda p: p.stat().st_size)
                size = target.stat().st_size
                if size > settings.max_download_size_bytes:
                    raise ValueError(
                        f"Downloaded file ({format_bytes(size)}) exceeds the {settings.max_download_size_mb} MB Telegram bot limit."
                    )
                media_type = "audio" if mode == "audio" else "video"
                return DownloadResult(
                    file_path=target,
                    file_paths=[target],
                    job_dir=job_dir,
                    title=str((info or {}).get("title") or target.stem)[:120],
                    platform=str((info or {}).get("extractor_key") or platform),
                    media_type=media_type,
                    file_size=size,
                )

        try:
            result = await asyncio.to_thread(_run_ydl)
            return result, ""
        except Exception as exc:
            # Automatic fallback if TikTok short URL turned out to be a photo slide
            if key == "tiktok" and mode != "audio":
                try:
                    images, title, _, _ = await self._extract_tiktok_photos(url, cookie_file)
                    if images:
                        result = await self._download_images_to_dir(
                            images, job_dir, "TikTok", title, _emit, cookie_file=cookie_file
                        )
                        return result, ""
                except Exception:
                    pass
            elif key == "instagram" and mode != "audio":
                try:
                    images, title, _ = await self._extract_instagram_photos(url)
                    if images:
                        result = await self._download_images_to_dir(
                            images, job_dir, "Instagram", title, _emit, cookie_file=None
                        )
                        return result, ""
                except Exception:
                    pass

            storage_service.remove_dir_safe(job_dir)
            msg = str(exc)
            lowered = msg.lower()
            if "private" in lowered or "login" in lowered or "sign in" in lowered or "cookies" in lowered:
                if key == "instagram":
                    return None, "Cannot download private or unavailable Instagram content."
                return (
                    None,
                    f"Cannot download {platform} content without authentication. Add cookies/{key}.txt if needed.",
                )
            return None, f"Download failed: {msg}"

    async def _download_direct(
        self, url: str, job_dir: Path, emit: Callable[[str], Awaitable[None]]
    ) -> DownloadResult:
        current_url = url
        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds, follow_redirects=False) as client:
            for _ in range(5):
                ok, err = await validate_public_url(current_url)
                if not ok:
                    raise ValueError(err)
                async with client.stream("GET", current_url) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                        current_url = httpx.URL(current_url).join(resp.headers["location"]).human_repr()
                        continue
                    resp.raise_for_status()
                    content_len = resp.headers.get("content-length")
                    if content_len and int(content_len) > settings.max_download_size_bytes:
                        raise ValueError(
                            f"Remote file exceeds {settings.max_download_size_mb} MB limit."
                        )
                    filename = Path(urlparse(current_url).path).name or "media_file"
                    ext = Path(filename).suffix
                    if not ext:
                        guessed = mimetypes.guess_extension(
                            (resp.headers.get("content-type") or "").split(";")[0].strip()
                        )
                        filename += guessed or ".bin"
                    out_path = job_dir / filename
                    downloaded = 0
                    with out_path.open("wb") as fh:
                        async for chunk in resp.aiter_bytes(chunk_size=65536):
                            downloaded += len(chunk)
                            if downloaded > settings.max_download_size_bytes:
                                raise ValueError(
                                    f"Download aborted: exceeded {settings.max_download_size_mb} MB limit."
                                )
                            fh.write(chunk)
                    await emit("Download complete. Uploading to Telegram...")
                    suffix = out_path.suffix.lower()
                    media_type = "document"
                    if suffix in {".mp4", ".webm", ".mov"}:
                        media_type = "video"
                    elif suffix in {".mp3", ".m4a", ".ogg", ".wav"}:
                        media_type = "audio"
                    elif suffix in IMAGE_EXTENSIONS:
                        media_type = "photo"
                    return DownloadResult(
                        file_path=out_path,
                        file_paths=[out_path],
                        job_dir=job_dir,
                        title=out_path.stem[:120],
                        platform="Direct URL",
                        media_type=media_type,
                        file_size=downloaded,
                    )
        raise ValueError("Too many redirects.")


downloader_service = DownloaderService()
