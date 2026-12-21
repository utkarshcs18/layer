"""OpenAI BYOK adapter."""

import httpx
from app.services.llm.base import BaseProvider, LLMProviderError


class OpenAIProvider(BaseProvider):
    default_model = "gpt-4o-mini"

    async def generate(
        self,
        api_key: str,
        model: str | None,
        system_prompt: str,
        messages: list[dict[str, str]],
    ) -> tuple[str, str]:
        chosen_model = model or self.default_model
        payload = {
            "model": chosen_model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "temperature": 0.2,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post("https://api.openai.com/v1/chat/completions", json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise LLMProviderError(
                "OpenAI timed out while generating a response. Try a shorter question or retry.",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise LLMProviderError(
                "Could not reach OpenAI API. Check your network connection.",
                status_code=502,
            ) from exc

        if resp.status_code == 401:
            raise LLMProviderError("Invalid OpenAI API key.", status_code=401)
        if resp.status_code == 429:
            raise LLMProviderError("OpenAI rate limit or quota exceeded.", status_code=429)
        if resp.status_code >= 400:
            raise LLMProviderError(f"OpenAI request failed (HTTP {resp.status_code}).", status_code=502)

        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return text, chosen_model
