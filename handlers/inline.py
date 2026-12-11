from __future__ import annotations

import hashlib

from aiogram import Router
from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
)

from bot.database import db
from bot.utils import escape_html
from handlers.calculator import safe_eval_math
from services.github_service import github_service
from services.search_service import search_service
from services.weather_service import WMO_CODES, weather_service

router = Router(name="inline")


def _result_id(prefix: str, seed: str) -> str:
    digest = hashlib.sha1(f"{prefix}:{seed}".encode("utf-8")).hexdigest()[:16]
    return f"{prefix}_{digest}"


def _article(
    rid: str,
    title: str,
    description: str,
    message_text: str,
    disable_preview: bool = True,
) -> InlineQueryResultArticle:
    return InlineQueryResultArticle(
        id=rid,
        title=title[:128],
        description=description[:256],
        input_message_content=InputTextMessageContent(
            message_text=message_text[:4096],
            disable_web_page_preview=disable_preview,
        ),
    )


@router.inline_query()
async def handle_inline_query(inline_query: InlineQuery) -> None:
    if not await db.settings.get_bool("feature_inline", default=True):
        await inline_query.answer(
            [
                _article(
                    "inline_disabled",
                    "Inline Mode Nonaktif",
                    "Fitur inline mode sedang dinonaktifkan oleh admin.",
                    "⚠️ Fitur inline mode sedang dinonaktifkan.",
                )
            ],
            cache_time=10,
            is_personal=True,
        )
        return

    query = (inline_query.query or "").strip()
    results: list[InlineQueryResultArticle] = []

    if not query:
        results = [
            _article(
                "guide_calc",
                "🧮 Kalkulator: ketik 'calc 25 * 4 + 10'",
                "Hitung ekspresi matematika langsung di chat mana saja",
                "💡 Contoh penggunaan inline:\n<code>@bot calc (25 * 4) + sqrt(144)</code>",
            ),
            _article(
                "guide_weather",
                "🌦 Cuaca: ketik 'cuaca Jakarta'",
                "Cek info cuaca terkini kota mana saja",
                "💡 Contoh penggunaan inline:\n<code>@bot cuaca Jakarta</code>",
            ),
            _article(
                "guide_gh",
                "🐙 GitHub Trending: ketik 'gh' atau 'gh python'",
                "Lihat repository GitHub trending hari ini",
                "💡 Contoh penggunaan inline:\n<code>@bot gh python</code>",
            ),
            _article(
                "guide_search",
                "🔎 Web Search: ketik 'search <kata kunci>'",
                "Cari informasi di web dan bagikan ke chat",
                "💡 Contoh penggunaan inline:\n<code>@bot search aiogram 3 documentation</code>",
            ),
        ]
        await inline_query.answer(results, cache_time=60, is_personal=False)
        return

    lowered = query.lower()

    # 1. Calculator mode: "calc <expr>" or pure math expression
    calc_expr = ""
    if lowered.startswith("calc "):
        calc_expr = query[5:].strip()
    elif any(op in query for op in ("+", "-", "*", "/", "^")) and not any(
        ch.isalpha() for ch in query.replace("sqrt", "").replace("pi", "")
    ):
        calc_expr = query

    if calc_expr:
        try:
            val = safe_eval_math(calc_expr)
            results.append(
                _article(
                    _result_id("calc", calc_expr),
                    f"🧮 Hasil: {val}",
                    f"{calc_expr} = {val}",
                    f"🧮 <b>Kalkulator</b>\n<code>{escape_html(calc_expr)}</code> = <b>{escape_html(str(val))}</b>",
                )
            )
        except Exception:
            pass

    # 2. Weather mode: "weather <city>" or "cuaca <city>"
    if lowered.startswith(("weather ", "cuaca ")):
        city = query.split(maxsplit=1)[1].strip()
        if city:
            report, err = await weather_service.get_weather_by_city(city)
            if report and not err:
                cur = report.current
                temp = cur.get("temperature_2m", "?")
                feels = cur.get("apparent_temperature", "?")
                humidity = cur.get("relative_humidity_2m", "?")
                wind = cur.get("wind_speed_10m", "?")
                wmo = WMO_CODES.get(int(cur.get("weather_code", 0)), "Unknown")
                text = (
                    f"🌦 <b>Cuaca — {escape_html(report.city_label)}</b>\n"
                    f"• Kondisi: <b>{escape_html(wmo)}</b>\n"
                    f"• Suhu: <code>{temp}°C</code> (terasa <code>{feels}°C</code>)\n"
                    f"• Kelembaban: <code>{humidity}%</code> • Angin: <code>{wind} km/h</code>"
                )
                results.append(
                    _article(
                        _result_id("weather", city),
                        f"🌦 {report.city_label}: {temp}°C ({wmo})",
                        f"Terasa {feels}°C • Kelembaban {humidity}% • Angin {wind} km/h",
                        text,
                    )
                )
            else:
                results.append(
                    _article(
                        _result_id("weather_err", city),
                        f"⚠️ Cuaca '{city}' tidak ditemukan",
                        err or "Coba nama kota lain",
                        f"⚠️ Gagal mengambil cuaca untuk <b>{escape_html(city)}</b>: {escape_html(err or 'Tidak ditemukan')}",
                    )
                )

    # 3. GitHub Trending mode: "gh [lang]" or "trending [lang]"
    elif lowered == "gh" or lowered.startswith("gh ") or lowered == "trending" or lowered.startswith("trending "):
        parts = query.split(maxsplit=1)
        lang = parts[1].strip().lower() if len(parts) > 1 else ""
        repos, err = await github_service.fetch_daily_trending(language=lang, limit=5)
        if repos and not err:
            results.append(
                _article(
                    _result_id("gh_digest", lang or "all"),
                    f"🐙 Kirim Digest GitHub Trending ({lang.title() if lang else 'Semua'})",
                    f"Bagikan {len(repos)} repo trending hari ini ke chat",
                    github_service.format_digest(repos, language=lang),
                    disable_preview=True,
                )
            )
            for repo in repos:
                results.append(
                    _article(
                        _result_id("gh_repo", repo.full_name),
                        f"⭐ {repo.stars} | {repo.full_name}",
                        f"[{repo.language}] {repo.description or 'No description'}",
                        (
                            f"🐙 <a href=\"{escape_html(repo.url)}\"><b>{escape_html(repo.full_name)}</b></a>\n"
                            f"⭐ {escape_html(repo.stars)} • 💻 {escape_html(repo.language)}\n"
                            f"<i>{escape_html(repo.description or 'Tanpa deskripsi')}</i>"
                        ),
                        disable_preview=False,
                    )
                )

    # 4. Web Search & Text Utilities (fallback or explicit "search <q>")
    else:
        search_q = query[7:].strip() if lowered.startswith("search ") else query
        if len(search_q) >= 2:
            search_results, _ = await search_service.search(search_q, max_results=4)
            for item in search_results:
                results.append(
                    _article(
                        _result_id("search", item.url),
                        f"🔎 {item.title}",
                        item.snippet or item.url,
                        (
                            f"🔎 <a href=\"{escape_html(item.url)}\"><b>{escape_html(item.title)}</b></a>\n"
                            f"{escape_html(item.snippet)}\n"
                            f"🔗 {escape_html(item.url)}"
                        ),
                        disable_preview=False,
                    )
                )

        # Quick text tools
        results.append(
            _article(
                _result_id("upper", query),
                f"🔠 UPPERCASE: {query.upper()[:40]}",
                "Kirim teks dalam huruf kapital",
                escape_html(query.upper()),
            )
        )
        results.append(
            _article(
                _result_id("stats", query),
                f"📊 Statistik Teks ({len(query)} karakter, {len(query.split())} kata)",
                "Hitung jumlah karakter & kata",
                (
                    f"📊 <b>Statistik Teks</b>\n"
                    f"• Karakter: <code>{len(query)}</code>\n"
                    f"• Kata: <code>{len(query.split())}</code>\n\n"
                    f"<blockquote>{escape_html(query)}</blockquote>"
                ),
            )
        )

    if not results:
        results.append(
            _article(
                _result_id("echo", query),
                f"💬 Kirim: {query[:40]}",
                "Kirim pesan teks ini ke chat",
                escape_html(query),
            )
        )

    await inline_query.answer(results[:15], cache_time=15, is_personal=False)
