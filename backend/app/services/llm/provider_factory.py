"""Factory for resolving BYOK LLM providers."""

from app.services.llm.anthropic_provider import AnthropicProvider
from app.services.llm.base import BaseProvider, LLMProviderError
from app.services.llm.custom_provider import CustomProvider
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.openai_provider import OpenAIProvider

_PROVIDERS: dict[str, BaseProvider] = {
    "openai": OpenAIProvider(),
    "gemini": GeminiProvider(),
    "anthropic": AnthropicProvider(),
    "custom": CustomProvider(),
}


def get_provider(name: str) -> BaseProvider:
    provider = _PROVIDERS.get(name.lower())
    if provider is None:
        raise LLMProviderError(f"Unsupported provider: {name}", status_code=400)
    return provider
