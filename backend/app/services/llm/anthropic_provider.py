"""Anthropic Claude BYOK adapter."""

import httpx
from app.services.llm.base import BaseProvider, LLMProviderError


class AnthropicProvider(BaseProvider):
    default_model = "claude-3-5-sonnet-latest"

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
            "max_tokens": 2048,
            "temperature": 0.2,
            "system": system_prompt,
            "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
        }
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post("https://api.anthropic.com/v1/messages", json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise LLMProviderError(
                "Anthropic timed out while generating a response. Try a shorter question or retry.",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise LLMProviderError(
                "Could not reach Anthropic API. Check your network connection.",
                status_code=502,
            ) from exc

        if resp.status_code == 401:
            raise LLMProviderError("Invalid Anthropic API key.", status_code=401)
        if resp.status_code == 429:
            raise LLMProviderError("Anthropic rate limit or quota exceeded.", status_code=429)
        if resp.status_code >= 400:
            raise LLMProviderError(f"Anthropic request failed (HTTP {resp.status_code}).", status_code=502)

        data = resp.json()
        blocks = data.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return text, chosen_model
