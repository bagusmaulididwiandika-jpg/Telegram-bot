from __future__ import annotations

import base64
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

from bot.logger import logger
from config import settings

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
WIKI_USER_AGENT = "TelegramSuperBot/1.0 (+https://core.telegram.org/bots; contact@example.com)"


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str = ""


class SearchService:
    """Pencarian web dengan beberapa penyedia dan fallback otomatis.

    Urutan penyedia:
    - Serper / Tavily bila API key tersedia.
    - DuckDuckGo HTML + Lite (with vqd), lalu Bing sebagai fallback.
    - DuckDuckGo Instant Answer, lalu Wikipedia bahasa Indonesia/Inggris.

    DuckDuckGo kerap mengembalikan halaman anti-bot (HTTP 202) tanpa hasil,
    sehingga Bing dan Wikipedia dipakai sebagai jaring pengaman.
    """

    def __init__(self, cache_ttl_seconds: int = 300) -> None:
        self._cache: dict[tuple[str, int], tuple[float, list[SearchResult]]] = {}
        self.cache_ttl = cache_ttl_seconds

    async def search(self, query: str, max_results: int = 5) -> tuple[list[SearchResult], str]:
        cleaned = " ".join(query.split())
        if not cleaned:
            return [], "Kata kunci pencarian tidak boleh kosong."

        max_results = max(1, min(10, max_results))
        cache_key = (cleaned.lower(), max_results)
        now = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached and (now - cached[0]) < self.cache_ttl:
            return cached[1], ""

        errors: list[str] = []
        for name, provider in self._provider_chain():
            try:
                results = await provider(cleaned, max_results)
                results = [r for r in results if r.title and r.url][:max_results]
                if results:
                    if len(self._cache) >= 200:
                        self._cache.clear()
                    self._cache[cache_key] = (now, results)
                    return results, ""
                errors.append(f"{name}: kosong")
            except Exception as exc:  # noqa: BLE001 - provider-specific errors are expected
                errors.append(f"{name}: {exc}")
                logger.debug("Pencarian via %s gagal: %s", name, exc)

        logger.warning("Semua penyedia pencarian gagal untuk %r: %s", cleaned, "; ".join(errors))
        return [], (
            "Pencarian sedang tidak tersedia. Coba lagi beberapa saat lagi, "
            "atau gunakan kata kunci yang lebih spesifik."
        )

    def _provider_chain(self):
        provider = settings.search_provider
        api_key = settings.search_api_key.strip()
        chain = []
        if provider == "serper" and api_key:
            chain.append(("Serper", lambda q, n: self._search_serper(q, api_key, n)))
        if provider == "tavily" and api_key:
            chain.append(("Tavily", lambda q, n: self._search_tavily(q, api_key, n)))
        if provider == "bing":
            chain.append(("Bing", self._search_bing))
        elif provider == "wikipedia":
            chain.append(("Wikipedia", self._search_wikipedia))
        else:
            chain.append(("DuckDuckGo", self._search_duckduckgo))
            chain.append(("Bing", self._search_bing))
            chain.append(("DuckDuckGo Instant Answer", self._search_duckduckgo_instant))
            chain.append(("Wikipedia", self._search_wikipedia))
        return chain

    # ------------------------------------------------------------------
    # Penyedia berbasis API key
    # ------------------------------------------------------------------
    async def _search_serper(self, query: str, api_key: str, max_results: int) -> list[SearchResult]:
        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            resp = await client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                json={"q": query, "num": max_results, "hl": "id", "gl": "id"},
            )
            resp.raise_for_status()
            data = resp.json()
        results: list[SearchResult] = []
        for item in (data.get("organic") or [])[:max_results]:
            results.append(
                SearchResult(
                    title=str(item.get("title") or "Tanpa judul"),
                    url=str(item.get("link") or ""),
                    snippet=str(item.get("snippet") or "")[:280],
                    source="Serper",
                )
            )
        return results

    async def _search_tavily(self, query: str, api_key: str, max_results: int) -> list[SearchResult]:
        async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
            resp = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": api_key,
                    "query": query,
                    "max_results": max_results,
                    "search_depth": "basic",
                },
            )
            resp.raise_for_status()
            data = resp.json()
        results: list[SearchResult] = []
        for item in (data.get("results") or [])[:max_results]:
            results.append(
                SearchResult(
                    title=str(item.get("title") or "Tanpa judul"),
                    url=str(item.get("url") or ""),
                    snippet=str(item.get("content") or "")[:280],
                    source="Tavily",
                )
            )
        return results

    # ------------------------------------------------------------------
    # DuckDuckGo
    # ------------------------------------------------------------------
    async def _search_duckduckgo(self, query: str, max_results: int) -> list[SearchResult]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
            "Referer": "https://duckduckgo.com/",
        }
        async with httpx.AsyncClient(
            timeout=min(settings.http_timeout_seconds, 8.0), follow_redirects=True
        ) as client:
            # Ambil vqd yang sekarang diwajibkan DuckDuckGo untuk hasil HTML.
            vqd = ""
            try:
                home = await client.get("https://duckduckgo.com/", params={"q": query}, headers=headers)
                match = re.search(r'vqd=["\']([\d-]+)["\']', home.text)
                if match:
                    vqd = match.group(1)
            except Exception:
                pass

            params = {"q": query}
            if vqd:
                params["vqd"] = vqd
            resp = await client.get("https://html.duckduckgo.com/html/", params=params, headers=headers)
            results = self._parse_ddg_html(resp.text, max_results)
            if results:
                return results

            # Fallback ke versi lite yang kadang masih terbuka.
            lite = await client.post(
                "https://lite.duckduckgo.com/lite/",
                data={"q": query},
                headers=headers,
            )
            return self._parse_ddg_lite(lite.text, max_results)

    @staticmethod
    def _parse_ddg_html(html: str, max_results: int) -> list[SearchResult]:
        soup = BeautifulSoup(html, "lxml")
        results: list[SearchResult] = []
        for block in soup.select(".result:not(.result--ad)")[: max_results * 2]:
            a_tag = block.select_one("a.result__a")
            if not a_tag:
                continue
            raw_href = str(a_tag.get("href") or "")
            parsed = urlparse(raw_href)
            qs = parse_qs(parsed.query)
            final_url = unquote(qs["uddg"][0]) if "uddg" in qs else raw_href
            if not final_url.startswith(("http://", "https://")):
                continue
            snip_tag = block.select_one(".result__snippet")
            snippet = snip_tag.get_text(" ", strip=True) if snip_tag else ""
            results.append(
                SearchResult(
                    title=a_tag.get_text(" ", strip=True),
                    url=final_url,
                    snippet=snippet[:280],
                    source="DuckDuckGo",
                )
            )
            if len(results) >= max_results:
                break
        return results

    @staticmethod
    def _parse_ddg_lite(html: str, max_results: int) -> list[SearchResult]:
        soup = BeautifulSoup(html, "lxml")
        results: list[SearchResult] = []
        for link in soup.select("a.result-link")[:max_results]:
            href = str(link.get("href") or "")
            if href.startswith("//"):
                href = "https:" + href
            parsed = urlparse(href)
            qs = parse_qs(parsed.query)
            final_url = unquote(qs["uddg"][0]) if "uddg" in qs else href
            if not final_url.startswith(("http://", "https://")):
                continue
            snippet = ""
            parent_row = link.find_parent("tr")
            if parent_row:
                next_row = parent_row.find_next_sibling("tr")
                if next_row:
                    snippet = next_row.get_text(" ", strip=True)
            results.append(
                SearchResult(
                    title=link.get_text(" ", strip=True),
                    url=final_url,
                    snippet=snippet[:280],
                    source="DuckDuckGo",
                )
            )
        return results

    async def _search_duckduckgo_instant(self, query: str, max_results: int) -> list[SearchResult]:
        async with httpx.AsyncClient(
            timeout=min(settings.http_timeout_seconds, 8.0), follow_redirects=True
        ) as client:
            resp = await client.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
                headers={"User-Agent": USER_AGENT},
            )
            resp.raise_for_status()
            data = resp.json()

        results: list[SearchResult] = []
        abstract = str(data.get("AbstractText") or data.get("Answer") or "").strip()
        if abstract:
            results.append(
                SearchResult(
                    title=str(data.get("Heading") or "Jawaban singkat"),
                    url=str(data.get("AbstractURL") or "https://duckduckgo.com/"),
                    snippet=abstract[:280],
                    source="DuckDuckGo",
                )
            )
        for topic in data.get("RelatedTopics") or []:
            if len(results) >= max_results:
                break
            if not isinstance(topic, dict) or not topic.get("Text"):
                continue
            url = str(topic.get("FirstURL") or "")
            if not url.startswith(("http://", "https://")):
                continue
            text = str(topic.get("Text") or "")
            title, _, snippet = text.partition(" - ")
            results.append(
                SearchResult(
                    title=(title or text)[:120],
                    url=url,
                    snippet=(snippet or text)[:280],
                    source="DuckDuckGo",
                )
            )
        return results[:max_results]

    # ------------------------------------------------------------------
    # Bing HTML (fallback yang paling andal tanpa API key)
    # ------------------------------------------------------------------
    async def _search_bing(self, query: str, max_results: int) -> list[SearchResult]:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept-Language": "id-ID,id;q=0.9,en;q=0.8",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        async with httpx.AsyncClient(
            timeout=min(settings.http_timeout_seconds, 8.0), follow_redirects=True
        ) as client:
            resp = await client.get(
                "https://www.bing.com/search",
                params={"q": query, "setlang": "id", "cc": "ID", "count": str(max_results * 2)},
                headers=headers,
            )
            resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")
        results: list[SearchResult] = []
        for li in soup.select("li.b_algo")[: max_results * 2]:
            a_tag = li.select_one("h2 a")
            if not a_tag:
                continue
            url = self._decode_bing_url(str(a_tag.get("href") or ""))
            if not url.startswith(("http://", "https://")):
                continue
            snippet_tag = (
                li.select_one(".b_caption p")
                or li.select_one("p")
                or li.select_one(".b_algoSlug")
            )
            snippet = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
            snippet = re.sub(r"\s*Baca selengkapnya\s*$", "", snippet, flags=re.IGNORECASE)
            results.append(
                SearchResult(
                    title=a_tag.get_text(" ", strip=True),
                    url=url,
                    snippet=snippet[:280],
                    source="Bing",
                )
            )
            if len(results) >= max_results:
                break
        return results

    @staticmethod
    def _decode_bing_url(href: str) -> str:
        """Buka URL redirect Bing (bing.com/ck/a?...&u=a1<base64>)."""
        parsed = urlparse(href)
        if "bing.com" not in parsed.netloc or not parsed.path.startswith("/ck/a"):
            return href
        qs = parse_qs(parsed.query)
        raw = (qs.get("u") or [""])[0]
        if not raw.startswith("a1"):
            return href
        encoded = raw[2:]
        encoded += "=" * (-len(encoded) % 4)
        try:
            decoded = base64.urlsafe_b64decode(encoded).decode("utf-8", errors="ignore").strip()
            return decoded if decoded.startswith(("http://", "https://")) else href
        except Exception:
            return href

    # ------------------------------------------------------------------
    # Wikipedia
    # ------------------------------------------------------------------
    async def _search_wikipedia(self, query: str, max_results: int) -> list[SearchResult]:
        headers = {"User-Agent": WIKI_USER_AGENT, "Accept": "application/json"}
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": query,
            "gsrlimit": max_results,
            "prop": "extracts|info",
            "exintro": 1,
            "explaintext": 1,
            "inprop": "url",
            "format": "json",
            "utf8": 1,
        }
        async with httpx.AsyncClient(
            timeout=min(settings.http_timeout_seconds, 8.0), follow_redirects=True
        ) as client:
            for lang in ("id", "en"):
                try:
                    resp = await client.get(
                        f"https://{lang}.wikipedia.org/w/api.php", params=params, headers=headers
                    )
                    if resp.status_code != 200:
                        continue
                    pages = ((resp.json().get("query") or {}).get("pages") or {})
                    results: list[SearchResult] = []
                    for page in pages.values():
                        title = str(page.get("title") or "")
                        extract = " ".join(str(page.get("extract") or "").split())
                        url = str(page.get("fullurl") or "")
                        if title and extract and url:
                            results.append(
                                SearchResult(
                                    title=title,
                                    url=url,
                                    snippet=extract[:280],
                                    source=f"Wikipedia ({lang})",
                                )
                            )
                    if results:
                        return results
                except Exception as exc:
                    logger.debug("Pencarian Wikipedia (%s) gagal: %s", lang, exc)
        return []

    # ------------------------------------------------------------------
    # Wikipedia article summary (dipakai /wiki)
    # ------------------------------------------------------------------
    async def wikipedia_summary(self, query: str) -> tuple[dict[str, str] | None, str]:
        headers = {"User-Agent": WIKI_USER_AGENT, "Accept": "application/json"}
        async with httpx.AsyncClient(
            timeout=min(settings.http_timeout_seconds, 8.0), follow_redirects=True
        ) as client:
            for lang in ("id", "en"):
                try:
                    resp = await client.get(
                        f"https://{lang}.wikipedia.org/w/api.php",
                        params={
                            "action": "query",
                            "generator": "search",
                            "gsrsearch": query,
                            "gsrlimit": 1,
                            "prop": "extracts|pageimages|info",
                            "exintro": 1,
                            "explaintext": 1,
                            "piprop": "thumbnail",
                            "pithumbsize": 720,
                            "inprop": "url",
                            "format": "json",
                            "utf8": 1,
                        },
                        headers=headers,
                    )
                    if resp.status_code != 200:
                        continue
                    pages = ((resp.json().get("query") or {}).get("pages") or {})
                    for page in pages.values():
                        extract = " ".join(str(page.get("extract") or "").split())
                        if not extract:
                            continue
                        thumbnail = str(((page.get("thumbnail") or {}).get("source")) or "")
                        return (
                            {
                                "title": str(page.get("title") or query),
                                "summary": extract,
                                "url": str(page.get("fullurl") or ""),
                                "thumbnail": thumbnail,
                                "lang": lang,
                            },
                            "",
                        )
                except Exception as exc:
                    logger.debug("Ringkasan Wikipedia (%s) gagal: %s", lang, exc)
        return None, "Artikel Wikipedia tidak ditemukan untuk kata kunci tersebut."


search_service = SearchService()