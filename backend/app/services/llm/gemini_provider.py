"""Google Gemini BYOK adapter."""

import httpx
from app.services.llm.base import BaseProvider, LLMProviderError


class GeminiProvider(BaseProvider):
    default_model = "gemini-2.5-flash"

    async def generate(
        self,
        api_key: str,
        model: str | None,
        system_prompt: str,
        messages: list[dict[str, str]],
    ) -> tuple[str, str]:
        chosen_model = model or self.default_model
        contents = [
            {
                "role": "model" if m["role"] == "assistant" else "user",
                "parts": [{"text": m["content"]}],
            }
            for m in messages
        ]
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.2},
        }
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{chosen_model}:generateContent"
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise LLMProviderError(
                "Gemini timed out while generating a response. Try a shorter question or retry.",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise LLMProviderError(
                "Could not reach Gemini API. Check your network connection.",
                status_code=502,
            ) from exc

        if resp.status_code in (401, 403):
            raise LLMProviderError("Invalid Gemini API key.", status_code=401)
        if resp.status_code == 429:
            raise LLMProviderError("Gemini rate limit or quota exceeded.", status_code=429)
        if resp.status_code >= 400:
            raise LLMProviderError(f"Gemini request failed (HTTP {resp.status_code}).", status_code=502)

        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMProviderError("Gemini returned no candidates.", status_code=502)
        parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts)
        return text, chosen_model
