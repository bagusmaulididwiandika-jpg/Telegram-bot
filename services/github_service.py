from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

from bot.logger import logger
from bot.utils import escape_html
from config import settings


@dataclass(slots=True)
class TrendingRepo:
    full_name: str
    url: str
    description: str
    language: str
    stars: str
    stars_today: str


class GitHubTrendingService:
    """Fetches daily trending GitHub repositories with HTML scraping and API fallback."""

    TRENDING_URL = "https://github.com/trending"
    SEARCH_API_URL = "https://api.github.com/search/repositories"

    @staticmethod
    def _headers() -> dict[str, str]:
        return {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }

    def _parse_trending_html(self, html: str, limit: int = 8) -> list[TrendingRepo]:
        soup = BeautifulSoup(html, "lxml")
        articles = soup.select("article.Box-row")
        repos: list[TrendingRepo] = []
        for article in articles[:limit]:
            title_link = article.select_one("h2 a")
            if not title_link:
                continue
            href = (title_link.get("href") or "").strip()
            full_name = " ".join(title_link.get_text(" ", strip=True).split()).replace(" / ", "/")
            if not full_name and href:
                full_name = href.strip("/")
            url = f"https://github.com{href}" if href.startswith("/") else f"https://github.com/{full_name}"

            desc_el = article.select_one("p")
            description = desc_el.get_text(" ", strip=True) if desc_el else ""

            lang_el = article.select_one("[itemprop='programmingLanguage']")
            language = lang_el.get_text(strip=True) if lang_el else "Unknown"

            stars_el = article.select_one("a[href$='/stargazers']")
            stars = stars_el.get_text(strip=True) if stars_el else "0"

            today_el = article.select_one("span.d-inline-block.float-sm-right")
            stars_today = today_el.get_text(" ", strip=True) if today_el else ""

            repos.append(
                TrendingRepo(
                    full_name=full_name,
                    url=url,
                    description=description[:220],
                    language=language,
                    stars=stars,
                    stars_today=stars_today,
                )
            )
        return repos

    async def _fetch_from_search_api(
        self, client: httpx.AsyncClient, language: str = "", limit: int = 8
    ) -> list[TrendingRepo]:
        since_date = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
        q_parts = [f"created:>={since_date}"]
        if language:
            q_parts.append(f"language:{language}")
        params = {
            "q": " ".join(q_parts),
            "sort": "stars",
            "order": "desc",
            "per_page": str(limit),
        }
        resp = await client.get(
            self.SEARCH_API_URL,
            params=params,
            headers={**self._headers(), "Accept": "application/vnd.github+json"},
        )
        resp.raise_for_status()
        items = resp.json().get("items") or []
        repos: list[TrendingRepo] = []
        for item in items[:limit]:
            repos.append(
                TrendingRepo(
                    full_name=item.get("full_name", "unknown/repo"),
                    url=item.get("html_url", "https://github.com"),
                    description=(item.get("description") or "")[:220],
                    language=item.get("language") or "Unknown",
                    stars=f"{int(item.get('stargazers_count') or 0):,}",
                    stars_today="new today",
                )
            )
        return repos

    async def fetch_daily_trending(
        self, language: str = "", limit: int = 8
    ) -> tuple[list[TrendingRepo], str | None]:
        lang_clean = language.strip().lower()
        target_url = (
            f"{self.TRENDING_URL}/{quote(lang_clean)}?since=daily"
            if lang_clean
            else f"{self.TRENDING_URL}?since=daily"
        )
        timeout = httpx.Timeout(settings.http_timeout_seconds)
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                try:
                    resp = await client.get(target_url, headers=self._headers())
                    if resp.status_code == 200:
                        repos = self._parse_trending_html(resp.text, limit=limit)
                        if repos:
                            return repos, None
                except Exception as exc:
                    logger.debug("GitHub trending HTML scrape failed, trying API fallback: %s", exc)

                repos = await self._fetch_from_search_api(client, language=lang_clean, limit=limit)
                if repos:
                    return repos, None
                return [], "Tidak ada repository trending ditemukan hari ini."
        except Exception as exc:
            logger.warning("GitHub trending fetch error: %s", exc)
            return [], str(exc)

    def format_digest(self, repos: list[TrendingRepo], language: str = "") -> str:
        today_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        lang_label = f" ({escape_html(language.title())})" if language else ""
        lines = [
            f"🐙 <b>GitHub Daily Trending{lang_label}</b> — <code>{today_str}</code>",
            "━━━━━━━━━━━━━━━━━━━━",
        ]
        for idx, repo in enumerate(repos, start=1):
            desc = escape_html(repo.description) if repo.description else "<i>Tanpa deskripsi</i>"
            today_badge = f" • 🔥 {escape_html(repo.stars_today)}" if repo.stars_today else ""
            lines.append(
                f"{idx}. <a href=\"{escape_html(repo.url)}\"><b>{escape_html(repo.full_name)}</b></a>\n"
                f"   ⭐ {escape_html(repo.stars)} • 💻 {escape_html(repo.language)}{today_badge}\n"
                f"   <i>{desc}</i>"
            )
        lines.append("\n🔔 <i>Ketik /github untuk atur notifikasi harian atau filter bahasa.</i>")
        return "\n".join(lines)


github_service = GitHubTrendingService()
