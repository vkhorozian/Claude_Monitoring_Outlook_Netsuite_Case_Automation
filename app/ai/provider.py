"""AI provider abstraction and Claude implementation."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class AIResponse:
    """Raw response returned by an AI provider."""

    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class AIProvider(ABC):
    """Abstract base class for AI providers."""

    @abstractmethod
    def analyze(self, system_prompt: str, user_prompt: str) -> AIResponse:
        """
        Send prompts to the AI and return the raw text response.

        Raises:
            AIProviderError: for recoverable transient errors (network, timeout, rate limit).
            AIProviderFatalError: for non-recoverable errors (bad API key, invalid request).
        """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider name."""


class AIProviderError(Exception):
    """Recoverable/transient AI provider error (eligible for retry)."""


class AIProviderFatalError(Exception):
    """Non-recoverable AI provider error (do not retry)."""


class ClaudeProvider(AIProvider):
    """Claude AI provider using the Anthropic SDK."""

    def __init__(self, api_key: str, model: str, max_tokens: int = 2048) -> None:
        self._api_key = api_key
        self._model = model
        self._max_tokens = max(1, int(max_tokens))
        self._client = None

    @property
    def provider_name(self) -> str:
        return "claude"

    @property
    def model(self) -> str:
        return self._model

    @property
    def max_tokens(self) -> int:
        return self._max_tokens

    def set_model(self, model: str) -> None:
        """Switch model id without recreating the Anthropic client."""
        new_model = (model or "").strip()
        if not new_model or new_model == self._model:
            return
        logger.info("Claude model changed: %s -> %s", self._model, new_model)
        self._model = new_model

    def set_max_tokens(self, max_tokens: int) -> None:
        """Update output token cap without recreating the Anthropic client."""
        new_max = max(1, int(max_tokens))
        if new_max == self._max_tokens:
            return
        logger.info("Claude max_tokens changed: %s -> %s", self._max_tokens, new_max)
        self._max_tokens = new_max

    @staticmethod
    def _extract_response_text(message) -> str:
        """
        Collect text from all text blocks in a Claude message.

        Newer models (e.g. Haiku 4.5) may return thinking blocks before the
        JSON/text block; reading only content[0] yields an empty string.
        """
        content = getattr(message, "content", None) or []
        parts: list[str] = []

        for block in content:
            block_type = getattr(block, "type", None)
            if block_type == "thinking":
                continue
            if block_type == "text" or block_type is None:
                text = getattr(block, "text", None)
                if text:
                    parts.append(str(text))

        return "\n".join(parts).strip()

    def _get_client(self):
        if self._client is None:
            try:
                import anthropic  # type: ignore[import]
            except ImportError as exc:
                raise AIProviderFatalError(
                    "anthropic package not installed. Run: pip install anthropic"
                ) from exc
            self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

    def analyze(self, system_prompt: str, user_prompt: str) -> AIResponse:
        import anthropic  # type: ignore[import]

        client = self._get_client()
        try:
            message = client.messages.create(
                model=self._model,
                max_tokens=self._max_tokens,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )
        except anthropic.APIConnectionError as exc:
            raise AIProviderError(f"Claude connection error: {exc}") from exc
        except anthropic.RateLimitError as exc:
            raise AIProviderError(f"Claude rate limit: {exc}") from exc
        except anthropic.APIStatusError as exc:
            if exc.status_code and exc.status_code >= 500:
                raise AIProviderError(f"Claude server error {exc.status_code}: {exc}") from exc
            raise AIProviderFatalError(f"Claude API error {exc.status_code}: {exc}") from exc

        text = self._extract_response_text(message)
        if not text:
            block_types = [
                getattr(block, "type", type(block).__name__)
                for block in (message.content or [])
            ]
            logger.warning(
                "Claude returned no text blocks model=%s output_tokens=%s block_types=%s",
                self._model,
                getattr(message.usage, "output_tokens", None),
                block_types,
            )

        input_tokens = getattr(message.usage, "input_tokens", None)
        output_tokens = getattr(message.usage, "output_tokens", None)

        logger.info(
            "Claude request complete model=%s input_tokens=%s output_tokens=%s",
            self._model,
            input_tokens,
            output_tokens,
        )
        return AIResponse(
            text=text,
            model=self._model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
