# AI contribution: 50% or more AI-generated
"""The provider interface, its response type and errors, and get_provider()."""

from dataclasses import dataclass
from typing import Protocol

from src.config import settings


@dataclass(frozen=True)
class ModelResponse:
    """One model reply, plus the metadata we save alongside it."""

    text: str
    provider: str
    model: str
    duration_ms: int
    # Token counts as the provider reports them; None when it doesn't (#161).
    prompt_tokens: int | None = None
    output_tokens: int | None = None


class ProviderError(Exception):
    """Base class for every provider failure, so callers never see httpx errors.

    `response` is set when the model did answer but the reply can't be used (cut
    off, blocked or empty). Its tokens were spent, so the run record and the
    monthly limits must count them (#222). Its text is empty or partial.
    """

    response: "ModelResponse | None" = None


class ProviderUnavailable(ProviderError):
    """The provider could not be reached."""


class ProviderTimeout(ProviderError):
    """The provider did not answer in time."""


class ProviderResponseError(ProviderError):
    """The provider answered, but with an error status or an unusable body."""

    def __init__(
        self, message: str, *, status_code: int | None = None, body: str | None = None
    ):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


class ProviderConfigError(ProviderError):
    """The settings don't describe a usable provider (unknown name, no model)."""


class UsageLimitExceeded(ProviderError):
    """A token or budget limit stopped the run (#222).

    Never retried: trying again would hit the same limit. The message is meant
    for staff, so it says which limit and how to get past it.
    """

    def __init__(self, message: str, *, response: ModelResponse | None = None):
        super().__init__(message)
        self.response = response


def output_cut_off(limit: int) -> str:
    """Staff-facing reason for a reply stopped by AI_MAX_OUTPUT_TOKENS."""
    return (
        f"The AI reply reached the {limit:,}-token limit per reply and was cut off. "
        "An admin can raise AI_MAX_OUTPUT_TOKENS."
    )


class ModelProvider(Protocol):
    """Anything that can turn a prompt into a ModelResponse."""

    def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        json_output: bool = False,
        output_schema: dict | None = None,
    ) -> ModelResponse: ...


def get_provider() -> ModelProvider:
    """Build the provider selected by AI_PROVIDER in the settings."""
    # Imported here because ollama.py imports this module for the error types.
    from src.ai.ollama import OllamaProvider
    from src.ai.redaction import RedactingProvider

    name = settings.AI_PROVIDER.strip().lower()
    if name == "gemini":
        return RedactingProvider(_gemini_provider())
    if name != "ollama":
        raise ProviderConfigError(
            f"Unknown AI_PROVIDER {settings.AI_PROVIDER!r}. Supported: 'ollama', 'gemini'."
        )
    if not settings.OLLAMA_MODEL:
        raise ProviderConfigError(
            "OLLAMA_MODEL is not set. Add it to your .env (see .env.example)."
        )
    # Every model call goes through here, so redacting here covers all of them (M14).
    return RedactingProvider(
        OllamaProvider(
            base_url=settings.OLLAMA_BASE_URL,
            model=settings.OLLAMA_MODEL,
            timeout=settings.OLLAMA_TIMEOUT_SECONDS,
            max_output_tokens=settings.AI_MAX_OUTPUT_TOKENS,
        )
    )


def _gemini_provider() -> ModelProvider:
    """The managed model used by the hosting spike (#221)."""
    from src.ai.gemini import GeminiProvider

    if not settings.GEMINI_API_KEY or not settings.GEMINI_MODEL:
        raise ProviderConfigError(
            "AI_PROVIDER=gemini needs GEMINI_API_KEY and GEMINI_MODEL in your .env."
        )
    return GeminiProvider(
        api_key=settings.GEMINI_API_KEY,
        model=settings.GEMINI_MODEL,
        timeout=settings.GEMINI_TIMEOUT_SECONDS,
        max_output_tokens=settings.AI_MAX_OUTPUT_TOKENS,
    )
