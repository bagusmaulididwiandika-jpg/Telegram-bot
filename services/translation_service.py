from __future__ import annotations

import httpx

from bot.logger import logger
from config import settings
from services.ai_service import ai_service


class TranslationService:
    """Fast translation via MyMemory public API with optional AI enhancement fallback."""

    MYMEMORY_URL = "https://api.mymemory.translated.net/get"

    async def translate(
        self,
        text: str,
        target_lang: str = "en",
        source_lang: str = "autodetect",
        user_id: int | None = None,
    ) -> tuple[str | None, str]:
        cleaned = text.strip()
        if not cleaned:
            return None, "Please provide text to translate."

        target = target_lang.strip().lower()[:12]
        source = source_lang.strip().lower()[:12]

        # If AI is enabled and text is long or target is a full language name, AI gives superior nuance
        if len(target) > 3 and ai_service.is_available and user_id is not None:
            return await ai_service.translate(user_id=user_id, text=cleaned, target_lang=target)

        langpair = f"{'en' if source == 'autodetect' else source}|{target}"
        try:
            async with httpx.AsyncClient(timeout=settings.http_timeout_seconds) as client:
                resp = await client.get(
                    self.MYMEMORY_URL,
                    params={"q": cleaned[:500], "langpair": langpair},
                )
                resp.raise_for_status()
                data = resp.json()
                translated = (data.get("responseData") or {}).get("translatedText")
                if translated:
                    return str(translated), ""
        except Exception as exc:
            logger.warning("MyMemory translation error: %s", exc)

        if ai_service.is_available and user_id is not None:
            return await ai_service.translate(user_id=user_id, text=cleaned, target_lang=target)

        return None, "Translation failed. Specify ISO language codes like `es`, `fr`, `de`, `ja`."


translation_service = TranslationService()
