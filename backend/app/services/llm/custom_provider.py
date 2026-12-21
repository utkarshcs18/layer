"""Custom OpenAI-compatible BYOK provider adapter."""

from urllib.parse import urlparse
import httpx
from app.services.llm.base import BaseProvider, LLMProviderError


def _validate_custom_endpoint(url: str) -> str:
    raw = url.strip()
    if not raw:
        raise LLMProviderError("Custom provider Base URL is required.", status_code=400)
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.hostname:
        raise LLMProviderError("Custom provider Base URL must be a valid https:// URL.", status_code=400)
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "169.254.169.254"} or host.startswith("10.") or host.startswith("192.168."):
        raise LLMProviderError("Private or local network URLs are not allowed for custom providers.", status_code=400)
    return raw.rstrip("/")


class CustomProvider(BaseProvider):
    default_model = "gpt-4o-mini"

    async def generate(
        self,
        api_key: str,
        model: str | None,
        system_prompt: str,
        messages: list[dict[str, str]],
        base_url: str | None = None,
        provider_name: str | None = None,
    ) -> tuple[str, str]:
        endpoint_base = _validate_custom_endpoint(base_url or "")
        endpoint = endpoint_base if endpoint_base.endswith("/chat/completions") else f"{endpoint_base}/chat/completions"
        chosen_model = model or self.default_model
        label = provider_name or "Custom provider"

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
                resp = await client.post(endpoint, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise LLMProviderError(
                f"{label} timed out while generating a response.",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise LLMProviderError(
                f"Could not reach {label} endpoint.",
                status_code=502,
            ) from exc

        if resp.status_code in (401, 403):
            raise LLMProviderError(f"Invalid API key for {label}.", status_code=401)
        if resp.status_code == 429:
            raise LLMProviderError(f"{label} rate limit or quota exceeded.", status_code=429)
        if resp.status_code >= 400:
            detail = ""
            try:
                err_data = resp.json()
                msg = err_data.get("error", {}).get("message") or err_data.get("message") or ""
                if isinstance(msg, str) and msg.strip():
                    detail = f": {msg.strip()[:200]}"
            except Exception:
                pass
            raise LLMProviderError(f"{label} request failed (HTTP {resp.status_code}){detail}", status_code=502)

        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return text, chosen_model
