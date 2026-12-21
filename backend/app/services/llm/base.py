"""Base LLM provider interface and normalized error type for BYOK adapters."""

from abc import ABC, abstractmethod


class LLMProviderError(Exception):
    """Normalized error raised by all BYOK LLM provider adapters."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class BaseProvider(ABC):
    """Common interface for OpenAI, Gemini, and Anthropic BYOK adapters."""

    default_model: str

    @abstractmethod
    async def generate(
        self,
        api_key: str,
        model: str | None,
        system_prompt: str,
        messages: list[dict[str, str]],
    ) -> tuple[str, str]:
        """Generate a completion using the user's transient API key. Returns (text, model_used)."""
