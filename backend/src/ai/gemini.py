# AI contribution: 50% or more AI-generated
"""ModelProvider implementation for Google's Gemini API (Spike #221).

Added so the hosting spike can run our regression cases on a managed model
through the same code path as Ollama. Select it with AI_PROVIDER=gemini plus
GEMINI_API_KEY and GEMINI_MODEL. The API key is sent in a header only; it is
never logged or put in an error message.

The free tier lets Google use requests to improve its products, so it is only
for synthetic test data. Real client documents would need the paid tier.
"""

import copy
import logging
import time

import httpx

from src.ai.provider import (
    ModelResponse,
    ProviderResponseError,
    ProviderTimeout,
    ProviderUnavailable,
    UsageLimitExceeded,
    output_cut_off,
)

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

_default_client = httpx.Client()

log = logging.getLogger(__name__)


class GeminiProvider:
    """Sends prompts to the Gemini generateContent endpoint."""

    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 120,
        base_url: str = DEFAULT_BASE_URL,
        client: httpx.Client | None = None,
        max_output_tokens: int | None = None,
    ):
        self._api_key = api_key
        self.model = model
        self.timeout = timeout
        self.base_url = base_url.rstrip("/")
        self.client = client or _default_client
        # Most tokens one reply may produce, thinking included (#222).
        self.max_output_tokens = max_output_tokens

    def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        json_output: bool = False,
        output_schema: dict | None = None,
    ) -> ModelResponse:
        config: dict = {"temperature": 0, "seed": 42}
        if self.max_output_tokens:
            config["maxOutputTokens"] = self.max_output_tokens
        if output_schema is not None:
            config["responseFormat"] = {
                "text": {
                    "mimeType": "APPLICATION_JSON",
                    "schema": gemini_schema(output_schema),
                }
            }
        elif json_output:
            config["responseFormat"] = {"text": {"mimeType": "APPLICATION_JSON"}}
        payload: dict = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        }
        if system is not None:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        start = time.perf_counter()
        body = self._post(f"/models/{self.model}:generateContent", payload)
        duration_ms = round((time.perf_counter() - start) * 1000)

        cut_off = bool(self.max_output_tokens) and _finish_reason(body) == "MAX_TOKENS"
        text, no_text = "", None
        # A cut-off reply may have no text at all, if thinking used up the cap.
        if not cut_off:
            try:
                text = _reply_text(body)
            except ProviderResponseError as error:
                no_text = error  # raised below, once its tokens are known
        usage = body.get("usageMetadata") if isinstance(body, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        output = _count(usage.get("candidatesTokenCount"))
        thoughts = _count(usage.get("thoughtsTokenCount"))
        # Thinking tokens are billed as output, so they count towards output here.
        if thoughts is not None:
            output = (output or 0) + thoughts
        prompt_tokens = _count(usage.get("promptTokenCount"))
        # Gemini leaves the output counts out when it blocks a reply: none were used.
        if no_text is not None and output is None and prompt_tokens is not None:
            output = 0
        log.debug(
            "Gemini %s replied in %d ms (prompt %d chars, reply %d chars)",
            self.model,
            duration_ms,
            len(prompt),
            len(text),
        )
        response = ModelResponse(
            text=text,
            provider=self.name,
            model=self.model,
            duration_ms=duration_ms,
            prompt_tokens=prompt_tokens,
            output_tokens=output,
        )
        if no_text is not None:
            # Blocked (e.g. SAFETY) or empty, but the prompt was still paid for.
            if prompt_tokens is not None:
                no_text.response = response
            raise no_text
        if cut_off:
            raise UsageLimitExceeded(
                output_cut_off(self.max_output_tokens), response=response
            )
        return response

    def _post(self, path: str, payload: dict):
        try:
            response = self.client.post(
                f"{self.base_url}{path}",
                json=payload,
                headers={"x-goog-api-key": self._api_key},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx.TimeoutException as error:
            raise ProviderTimeout(
                f"Gemini did not answer within {self.timeout}s"
            ) from error
        except httpx.ConnectError as error:
            raise ProviderUnavailable("Cannot reach the Gemini API") from error
        except httpx.HTTPStatusError as error:
            # 429 means the free-tier quota is used up for now; like 5xx it is
            # temporary, and ProviderResponseError is retried by the job runner.
            raise ProviderResponseError(
                f"Gemini rejected the request with status {error.response.status_code}"
                f"{_api_error(error.response)}",
                status_code=error.response.status_code,
                body=error.response.text,
            ) from error
        except httpx.HTTPError as error:
            raise ProviderUnavailable(
                f"Request to the Gemini API failed: {type(error).__name__}"
            ) from error
        try:
            return response.json()
        except ValueError as error:
            raise ProviderResponseError("Gemini reply is not JSON") from error


def gemini_schema(schema: dict) -> dict:
    """Our JSON Schema with $ref/$defs inlined; Gemini's subset has no $ref."""
    definitions = schema.get("$defs", {})

    def resolve(node, seen: tuple[str, ...]):
        if isinstance(node, list):
            return [resolve(item, seen) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            name = node["$ref"].rsplit("/", 1)[-1]
            if name in seen or name not in definitions:
                raise ValueError(f"Cannot inline schema reference {node['$ref']!r}")
            merged = {
                **definitions[name],
                **{k: v for k, v in node.items() if k != "$ref"},
            }
            return resolve(merged, (*seen, name))
        return {
            key: resolve(value, seen) for key, value in node.items() if key != "$defs"
        }

    return resolve(copy.deepcopy(schema), ())


def _finish_reason(body) -> str | None:
    try:
        return body["candidates"][0].get("finishReason")
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def _reply_text(body) -> str:
    """The answer text, without any 'thought' parts."""
    try:
        candidate = body["candidates"][0]
        parts = candidate["content"]["parts"]
    except (KeyError, IndexError, TypeError) as error:
        feedback = body.get("promptFeedback") if isinstance(body, dict) else None
        reason = feedback.get("blockReason") if isinstance(feedback, dict) else None
        raise ProviderResponseError(
            f"Gemini reply has no answer (block reason: {reason or 'none given'})"
        ) from error
    if not isinstance(parts, list):
        parts = []
    text = "".join(
        part["text"]
        for part in parts
        if isinstance(part, dict)
        and isinstance(part.get("text"), str)
        and not part.get("thought")
    )
    if not text:
        raise ProviderResponseError(
            f"Gemini reply has no text (finish reason: {candidate.get('finishReason')})"
        )
    return text


def _count(value) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _api_error(response: httpx.Response) -> str:
    """Google's short error reason, e.g. ': RESOURCE_EXHAUSTED (Quota exceeded...)'.

    Gemini error replies describe the request settings, not the documents, so
    the reason is safe to show; it is cut short anyway.
    """
    try:
        error = response.json()["error"]
        status = str(error.get("status") or "").strip()
        message = " ".join(str(error.get("message") or "").split())[:200]
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""
    if not status and not message:
        return ""
    return f": {status} ({message})" if message else f": {status}"
