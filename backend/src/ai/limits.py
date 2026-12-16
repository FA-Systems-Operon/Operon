# AI contribution: 50% or more AI-generated
"""Per-run token limit (#222).

A run is one attempt of an onboarding job: the first model call, plus the
repair call when the first reply fails validation. TokenLimitedProvider adds up
the tokens of every call in the run and stops it once they pass the limit, so a
loop or an oversized document can't keep spending.
"""

import logging

from src.ai.provider import ModelProvider, ModelResponse, UsageLimitExceeded

log = logging.getLogger(__name__)

# Our prompts measure 4.5 to 4.8 characters per token (Gemini and qwen2.5, #221).
# 5 keeps the estimate a little low, so a normal draft that fits isn't refused.
CHARS_PER_TOKEN = 5


class TokenLimitedProvider:
    """Passes calls to the inner provider until the run's tokens pass max_tokens.

    - Before a call: refuse it if the run has already used up its tokens, or if
      the prompt alone would go over, so an oversized document is never sent.
    - After a call: stop the run if this reply took it over the limit. The
      reply is not used, so no draft is saved from an over-limit run.

    A reply without token counts can't be counted; it is logged and the run
    continues. max_tokens 0 turns the limit off.
    """

    def __init__(self, inner: ModelProvider, max_tokens: int):
        self.inner = inner
        self.max_tokens = max_tokens
        self.used = 0

    def generate(self, prompt: str, **kwargs) -> ModelResponse:
        if self.max_tokens and self.used >= self.max_tokens:
            raise UsageLimitExceeded(self._message())
        needed = self.used + len(prompt) // CHARS_PER_TOKEN
        if self.max_tokens and needed > self.max_tokens:
            raise UsageLimitExceeded(
                f"This draft needs about {needed:,} AI tokens or more, over the limit "
                f"of {self.max_tokens:,} per draft, so it was stopped before the AI "
                "call. Use shorter documents, or ask an admin to raise "
                "AI_RUN_MAX_TOKENS."
            )
        response = self.inner.generate(prompt, **kwargs)
        if response.prompt_tokens is None or response.output_tokens is None:
            log.warning(
                "%s did not report token counts; the run limit can't count this call",
                response.provider,
            )
        else:
            self.used += response.prompt_tokens + response.output_tokens
        if self.max_tokens and self.used > self.max_tokens:
            raise UsageLimitExceeded(self._message())
        return response

    def _message(self) -> str:
        return (
            f"This draft used {self.used:,} AI tokens and reached the limit of "
            f"{self.max_tokens:,} per draft, so it was stopped. "
            "An admin can raise AI_RUN_MAX_TOKENS."
        )
