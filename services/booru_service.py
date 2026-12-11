from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from bot.logger import logger
from config import settings

MAX_BOORU_COUNT = 10
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

BOORU_SITES: dict[str, str] = {
    "danbooru": "Danbooru",
    "gelbooru": "Gelbooru",
    "safebooru": "Safebooru",
    "konachan": "Konachan",
}


@dataclass(slots=True)
class BooruPost:
    site: str
    post_id: int
    file_url: str
    preview_url: str
    tags: str
    rating: str
    source_page: str


class BooruService:
    """Exclusive Admin Booru Downloader supporting Danbooru, Gelbooru, Safebooru, and Konachan."""

    @staticmethod
    def clamp_count(count: int) -> int:
        return max(1, min(MAX_BOORU_COUNT, int(count)))

    @staticmethod
    def _headers(site: str) -> dict[str, str]:
        referers = {
            "danbooru": "https://danbooru.donmai.us/",
            "gelbooru": "https://gelbooru.com/",
            "safebooru": "https://safebooru.org/",
            "konachan": "https://konachan.com/",
        }
        return {
            "User-Agent": "TelegramSuperBot/2.0 (BooruDownloader; +https://github.com)",
            "Accept": "application/json",
            "Referer": referers.get(site, "https://danbooru.donmai.us/"),
        }

    @staticmethod
    def _is_image_url(url: str) -> bool:
        if not url or not url.startswith(("http://", "https://")):
            return False
        path = urlparse(url).path.lower()
        return any(path.endswith(ext) for ext in IMAGE_EXTENSIONS)

    def _normalize_post(self, site: str, raw: dict[str, Any]) -> BooruPost | None:
        post_id = int(raw.get("id") or 0)
        file_url = str(raw.get("file_url") or raw.get("large_file_url") or "").strip()
        preview_url = str(raw.get("preview_file_url") or raw.get("preview_url") or file_url).strip()

        if site == "safebooru" and not file_url:
            directory = raw.get("directory")
            image = raw.get("image")
            if directory and image:
                file_url = f"https://safebooru.org/images/{directory}/{image}"
                preview_url = f"https://safebooru.org/thumbnails/{directory}/thumbnail_{image}"

        if file_url.startswith("//"):
            file_url = f"https:{file_url}"
        if preview_url.startswith("//"):
            preview_url = f"https:{preview_url}"

        if not self._is_image_url(file_url):
            return None

        tags = str(raw.get("tag_string") or raw.get("tags") or "").strip()
        rating = str(raw.get("rating") or "?").strip()

        source_map = {
            "danbooru": f"https://danbooru.donmai.us/posts/{post_id}",
            "gelbooru": f"https://gelbooru.com/index.php?page=post&s=view&id={post_id}",
            "safebooru": f"https://safebooru.org/index.php?page=post&s=view&id={post_id}",
            "konachan": f"https://konachan.com/post/show/{post_id}",
        }
        return BooruPost(
            site=site,
            post_id=post_id,
            file_url=file_url,
            preview_url=preview_url or file_url,
            tags=tags[:200],
            rating=rating,
            source_page=source_map.get(site, file_url),
        )

    async def fetch_posts(
        self,
        site: str,
        tags: str = "",
        count: int = 5,
    ) -> tuple[list[BooruPost], str | None]:
        site_key = site.strip().lower()
        if site_key not in BOORU_SITES:
            return [], f"Situs booru tidak didukung: {site}"

        clamped = self.clamp_count(count)
        api_limit = min(40, clamped * 3)
        cleaned_tags = tags.strip()
        if cleaned_tags.lower() in {"", "latest", "recent"}:
            cleaned_tags = ""
        elif cleaned_tags.lower() == "random" and site_key == "danbooru":
            cleaned_tags = "order:random"

        params: dict[str, Any]
        if site_key == "danbooru":
            url = "https://danbooru.donmai.us/posts.json"
            params = {"limit": api_limit}
            if cleaned_tags:
                params["tags"] = cleaned_tags
        elif site_key == "gelbooru":
            url = "https://gelbooru.com/index.php"
            params = {
                "page": "dapi",
                "s": "post",
                "q": "index",
                "json": 1,
                "limit": api_limit,
            }
            if cleaned_tags:
                params["tags"] = cleaned_tags
        elif site_key == "safebooru":
            url = "https://safebooru.org/index.php"
            params = {
                "page": "dapi",
                "s": "post",
                "q": "index",
                "json": 1,
                "limit": api_limit,
            }
            if cleaned_tags:
                params["tags"] = cleaned_tags
        else:  # konachan
            url = "https://konachan.com/post.json"
            params = {"limit": api_limit}
            if cleaned_tags:
                params["tags"] = cleaned_tags

        timeout = httpx.Timeout(settings.http_timeout_seconds)
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                resp = await client.get(url, params=params, headers=self._headers(site_key))
                resp.raise_for_status()
                payload = resp.json()

            if isinstance(payload, dict):
                raw_items = payload.get("post") or payload.get("posts") or []
            elif isinstance(payload, list):
                raw_items = payload
            else:
                raw_items = []

            posts: list[BooruPost] = []
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                normalized = self._normalize_post(site_key, item)
                if normalized:
                    posts.append(normalized)
                    if len(posts) >= clamped:
                        break

            if not posts:
                return [], f"Tidak ada gambar ditemukan di {BOORU_SITES[site_key]} untuk tag '{tags or 'latest'}'."
            return posts, None
        except Exception as exc:
            logger.warning("Booru fetch error (%s): %s", site_key, exc)
            return [], str(exc)

    async def download_posts(self, posts: list[BooruPost], dest_dir: Path) -> list[tuple[BooruPost, Path]]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        results: list[tuple[BooruPost, Path]] = []
        timeout = httpx.Timeout(max(20, settings.http_timeout_seconds))
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            for idx, post in enumerate(posts[:MAX_BOORU_COUNT], start=1):
                try:
                    resp = await client.get(post.file_url, headers=self._headers(post.site))
                    resp.raise_for_status()
                    data = resp.content
                    if not data or len(data) > 20 * 1024 * 1024:
                        continue
                    ext = Path(urlparse(post.file_url).path).suffix.lower()
                    if ext not in IMAGE_EXTENSIONS:
                        ext = ".jpg"
                    file_path = dest_dir / f"{post.site}_{post.post_id}_{idx}{ext}"
                    file_path.write_bytes(data)
                    results.append((post, file_path))
                except Exception as exc:
                    logger.debug("Booru image download failed (%s): %s", post.file_url, exc)
        return results


booru_service = BooruService()
