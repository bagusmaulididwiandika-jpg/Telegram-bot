from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Any

import feedparser
import httpx
from bs4 import BeautifulSoup

from bot.utils import validate_public_url
from config import settings


USER_AGENT = "TelegramSuperBot/1.0 (+https://core.telegram.org/bots)"


@dataclass
class ScrapeResult:
    final_url: str
    status_code: int
    elapsed_ms: int
    content_type: str
    title: str
    description: str
    og_data: dict[str, str]
    text_excerpt: str
    content_hash: str
    links_count: int


class ScraperService:
    """SSRF-protected web scraper, HTTP checker, and RSS parser."""

    async def fetch_safe(self, url: str) -> tuple[httpx.Response | None, int, str]:
        current_url = url.strip()
        started = time.monotonic()
        headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}

        async with httpx.AsyncClient(
            timeout=settings.http_timeout_seconds, follow_redirects=False
        ) as client:
            for _ in range(5):
                ok, err = await validate_public_url(current_url)
                if not ok:
                    return None, 0, err
                try:
                    resp = await client.get(current_url, headers=headers)
                except httpx.HTTPError as exc:
                    return None, 0, f"HTTP request failed: {exc}"

                if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                    current_url = httpx.URL(current_url).join(resp.headers["location"]).human_repr()
                    continue

                elapsed_ms = int((time.monotonic() - started) * 1000)
                if len(resp.content) > settings.max_scrape_bytes:
                    # Truncate large bodies in memory safely for HTML inspection
                    resp._content = resp.content[: settings.max_scrape_bytes]  # noqa: SLF001
                return resp, elapsed_ms, ""

        return None, 0, "Too many redirects."

    async def scrape_url(self, url: str) -> tuple[ScrapeResult | None, str]:
        resp, elapsed_ms, err = await self.fetch_safe(url)
        if not resp:
            return None, err

        content_type = resp.headers.get("content-type", "unknown").split(";")[0].strip()
        body_bytes = resp.content
        content_hash = hashlib.sha256(body_bytes).hexdigest()

        title = ""
        description = ""
        og_data: dict[str, str] = {}
        text_excerpt = ""
        links_count = 0

        if "html" in content_type.lower() or "xml" in content_type.lower():
            soup = BeautifulSoup(resp.text, "lxml")
            if soup.title and soup.title.string:
                title = soup.title.string.strip()
            meta_desc = soup.find("meta", attrs={"name": "description"})
            if meta_desc and meta_desc.get("content"):
                description = str(meta_desc["content"]).strip()

            for tag in soup.find_all("meta"):
                prop = tag.get("property") or tag.get("name") or ""
                if isinstance(prop, str) and (prop.startswith("og:") or prop.startswith("twitter:")):
                    val = tag.get("content")
                    if val:
                        og_data[prop] = str(val).strip()

            links_count = len(soup.find_all("a", href=True))
            for noise in soup(["script", "style", "noscript", "svg"]):
                noise.decompose()
            cleaned = " ".join(soup.get_text(separator=" ").split())
            text_excerpt = cleaned[:2500]
            content_hash = hashlib.sha256(cleaned.encode("utf-8", errors="ignore")).hexdigest()
        else:
            text_excerpt = resp.text[:1500] if "text" in content_type.lower() else f"[{content_type}]"

        return (
            ScrapeResult(
                final_url=str(resp.url),
                status_code=resp.status_code,
                elapsed_ms=elapsed_ms,
                content_type=content_type,
                title=title or og_data.get("og:title", "No title"),
                description=description or og_data.get("og:description", ""),
                og_data=og_data,
                text_excerpt=text_excerpt,
                content_hash=content_hash,
                links_count=links_count,
            ),
            "",
        )

    async def fetch_rss(self, feed_url: str, max_items: int = 5) -> tuple[dict[str, Any] | None, str]:
        resp, _, err = await self.fetch_safe(feed_url)
        if not resp:
            return None, err
        if resp.status_code >= 400:
            return None, f"Feed returned HTTP {resp.status_code}."

        parsed = feedparser.parse(resp.text)
        feed_title = str(parsed.feed.get("title") or feed_url)
        entries: list[dict[str, str]] = []
        for entry in (parsed.entries or [])[:max_items]:
            entry_id = str(entry.get("id") or entry.get("link") or entry.get("title") or "")
            entries.append(
                {
                    "id": entry_id,
                    "title": str(entry.get("title") or "Untitled"),
                    "link": str(entry.get("link") or ""),
                    "published": str(entry.get("published") or ""),
                    "summary": BeautifulSoup(str(entry.get("summary") or ""), "lxml").get_text(" ").strip()[:240],
                }
            )
        return {"title": feed_title, "entries": entries}, ""


scraper_service = ScraperService()
