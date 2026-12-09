from __future__ import annotations

import asyncio
from typing import Any

from bot.database import db
from bot.logger import logger
from config import settings


class AIService:
    """Multi-provider AI assistant (Gemini + OpenAI-compatible) with graceful degradation."""

    @property
    def is_available(self) -> bool:
        return settings.ai_enabled

    @property
    def active_provider(self) -> str | None:
        return settings.active_ai_provider

    def default_model(self, provider: str | None = None) -> str:
        prov = provider or self.active_provider
        if prov == "gemini":
            return settings.gemini_model
        if prov == "openai":
            return settings.openai_model
        return "disabled"

    def _resolve_provider_and_model(self, user_model: str | None = None) -> tuple[str | None, str]:
        prov = self.active_provider
        if not prov:
            return None, ""
        if user_model and user_model.strip():
            model = user_model.strip()
            # Infer provider from model prefix if both keys exist
            if model.startswith("gemini") and settings.gemini_api_key.strip():
                return "gemini", model
            if not model.startswith("gemini") and settings.openai_api_key.strip():
                return "openai", model
            return prov, model
        return prov, self.default_model(prov)

    async def generate_reply(
        self,
        user_id: int,
        prompt: str,
        system_instruction: str = "You are a helpful, concise, accurate Telegram assistant.",
        use_history: bool = True,
        user_model: str | None = None,
    ) -> tuple[str | None, str]:
        provider, model = self._resolve_provider_and_model(user_model)
        if not provider:
            return (
                None,
                "AI Assistant is currently disabled because no GEMINI_API_KEY or OPENAI_API_KEY is configured.",
            )

        history_msgs: list[dict[str, str]] = []
        if use_history:
            turns = await db.ai.get_history(user_id, limit=settings.ai_max_history)
            for turn in turns:
                history_msgs.append({"role": turn.role, "content": turn.content})

        try:
            if provider == "gemini":
                reply_text = await self._call_gemini(model, prompt, system_instruction, history_msgs)
            else:
                reply_text = await self._call_openai(model, prompt, system_instruction, history_msgs)
        except Exception as exc:
            logger.error("AI generation failed (%s/%s): %s", provider, model, exc)
            return None, f"AI request failed ({provider}): {exc}"

        if use_history and reply_text:
            await db.ai.add_turn(user_id, "user", prompt, provider, model)
            await db.ai.add_turn(user_id, "assistant", reply_text, provider, model)
        return reply_text, ""

    async def _call_gemini(
        self,
        model: str,
        prompt: str,
        system_instruction: str,
        history: list[dict[str, str]],
    ) -> str:
        from google import genai
        from google.genai import types

        def _invoke() -> str:
            client = genai.Client(api_key=settings.gemini_api_key.strip())
            contents: list[Any] = []
            for item in history:
                role = "model" if item["role"] == "assistant" else "user"
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=item["content"])]))
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=prompt)]))
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(system_instruction=system_instruction),
            )
            return (response.text or "").strip() or "No response generated."

        return await asyncio.to_thread(_invoke)

    async def _call_openai(
        self,
        model: str,
        prompt: str,
        system_instruction: str,
        history: list[dict[str, str]],
    ) -> str:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(
            api_key=settings.openai_api_key.strip(),
            base_url=settings.openai_base_url.strip() or "https://api.openai.com/v1",
        )
        messages: list[dict[str, str]] = [{"role": "system", "content": system_instruction}]
        for item in history:
            role = "assistant" if item["role"] == "assistant" else "user"
            messages.append({"role": role, "content": item["content"]})
        messages.append({"role": "user", "content": prompt})

        resp = await client.chat.completions.create(model=model, messages=messages)
        content = resp.choices[0].message.content if resp.choices else ""
        return (content or "").strip() or "No response generated."

    async def summarize(self, user_id: int, text: str, user_model: str | None = None) -> tuple[str | None, str]:
        return await self.generate_reply(
            user_id=user_id,
            prompt=f"Summarize the following text clearly using concise bullet points:\n\n{text}",
            system_instruction="You summarize text accurately and concisely.",
            use_history=False,
            user_model=user_model,
        )

    async def rewrite(self, user_id: int, text: str, style: str = "clear and professional", user_model: str | None = None) -> tuple[str | None, str]:
        return await self.generate_reply(
            user_id=user_id,
            prompt=f"Rewrite the following text in a {style} tone while preserving its meaning:\n\n{text}",
            system_instruction="You are an expert editor.",
            use_history=False,
            user_model=user_model,
        )

    async def explain_code(self, user_id: int, code: str, user_model: str | None = None) -> tuple[str | None, str]:
        return await self.generate_reply(
            user_id=user_id,
            prompt=f"Explain what this code does, step by step, and note any potential edge cases:\n\n```\n{code}\n```",
            system_instruction="You are a senior software engineer explaining code clearly.",
            use_history=False,
            user_model=user_model,
        )

    async def translate(self, user_id: int, text: str, target_lang: str, user_model: str | None = None) -> tuple[str | None, str]:
        return await self.generate_reply(
            user_id=user_id,
            prompt=f"Translate the following text into {target_lang}. Return only the natural translation:\n\n{text}",
            system_instruction="You are an accurate multilingual translator.",
            use_history=False,
            user_model=user_model,
        )


ai_service = AIService()
