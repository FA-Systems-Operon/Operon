# AI contribution: 50% or more AI-generated
"""Gemini adapter for the hosting spike (#221). The API is faked with httpx.MockTransport."""

import json

import httpx
import pytest

from src.ai import (
    ProviderConfigError,
    ProviderResponseError,
    ProviderTimeout,
    ProviderUnavailable,
    get_provider,
)
from src.ai.gemini import GeminiProvider, gemini_schema
from src.ai.redaction import RedactingProvider
from src.ai.source_prompt import SourceInput, source_profile_schema
from src.config import settings

FAKE_KEY = "test-key-not-real"


def reply(text="ok", usage=None, **extra):
    body = {
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}]
    }
    if usage is not None:
        body["usageMetadata"] = usage
    body.update(extra)
    return body


def make_provider(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GeminiProvider(api_key=FAKE_KEY, model="gemini-test", client=client)


def test_sends_prompt_schema_and_key_header():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=reply('{"a": 1}'))

    schema = {"type": "object", "properties": {"a": {"type": "integer"}}}
    make_provider(handler).generate("hello", system="be brief", output_schema=schema)

    request = seen[0]
    assert request.url.path == "/v1beta/models/gemini-test:generateContent"
    assert request.headers["x-goog-api-key"] == FAKE_KEY
    # The key travels only in the header, never in the address.
    assert FAKE_KEY not in str(request.url)
    body = json.loads(request.content)
    assert body["contents"] == [{"role": "user", "parts": [{"text": "hello"}]}]
    assert body["systemInstruction"] == {"parts": [{"text": "be brief"}]}
    config = body["generationConfig"]
    assert config["temperature"] == 0
    assert config["responseFormat"] == {
        "text": {"mimeType": "APPLICATION_JSON", "schema": schema}
    }


def test_json_output_without_schema_asks_for_json():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=reply("{}"))

    make_provider(handler).generate("x", json_output=True)

    assert seen[0]["generationConfig"]["responseFormat"] == {
        "text": {"mimeType": "APPLICATION_JSON"}
    }
    assert "systemInstruction" not in seen[0]


def test_tokens_include_thinking_and_thoughts_are_not_in_the_text():
    body = reply(
        usage={
            "promptTokenCount": 900,
            "candidatesTokenCount": 120,
            "thoughtsTokenCount": 30,
        }
    )
    body["candidates"][0]["content"]["parts"] = [
        {"text": "thinking...", "thought": True},
        {"text": "answer"},
    ]
    response = make_provider(lambda r: httpx.Response(200, json=body)).generate("x")

    assert response.text == "answer"
    assert response.provider == "gemini"
    assert response.model == "gemini-test"
    assert (response.prompt_tokens, response.output_tokens) == (900, 150)


def test_missing_usage_gives_no_token_counts():
    response = make_provider(lambda r: httpx.Response(200, json=reply())).generate("x")

    assert (response.prompt_tokens, response.output_tokens) == (None, None)


@pytest.mark.parametrize(
    "body",
    [
        {"promptFeedback": {"blockReason": "SAFETY"}},
        {"candidates": []},
        {"candidates": [{"content": {"parts": []}, "finishReason": "MAX_TOKENS"}]},
    ],
)
def test_reply_without_answer_text_is_an_error(body):
    provider = make_provider(lambda r: httpx.Response(200, json=body))

    with pytest.raises(ProviderResponseError):
        provider.generate("x")


def test_quota_error_keeps_status_and_hides_the_key():
    provider = make_provider(
        lambda r: httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED"}})
    )

    with pytest.raises(ProviderResponseError) as caught:
        provider.generate("x")

    assert caught.value.status_code == 429
    assert FAKE_KEY not in str(caught.value)


def test_timeout_is_a_provider_timeout():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderTimeout):
        make_provider(handler).generate("x")


def test_draft_schema_is_inlined_without_references():
    sources = [
        SourceInput(document_id="d1", kind="transcript", text="t"),
        SourceInput(document_id="d2", kind="intake", text="i"),
    ]
    schema = source_profile_schema(sources)
    assert "$defs" in schema

    inlined = gemini_schema(schema)

    text = json.dumps(inlined)
    assert "$ref" not in text and "$defs" not in text
    # The per-run document ID limits survive the inlining.
    assert text.count('"enum": ["d1", "d2"]') >= 2
    # The original schema is not changed.
    assert "$defs" in schema


def test_unknown_reference_is_rejected():
    with pytest.raises(ValueError):
        gemini_schema({"$ref": "#/$defs/Missing", "$defs": {}})


def test_get_provider_builds_a_redacting_gemini_provider(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-test")

    provider = get_provider()

    assert isinstance(provider, RedactingProvider)
    assert provider.name == "gemini"


@pytest.mark.parametrize("missing", ["GEMINI_API_KEY", "GEMINI_MODEL"])
def test_get_provider_needs_key_and_model(monkeypatch, missing):
    monkeypatch.setattr(settings, "AI_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-test")
    monkeypatch.setattr(settings, missing, "")

    with pytest.raises(ProviderConfigError, match="GEMINI_API_KEY and GEMINI_MODEL"):
        get_provider()


def test_rejection_message_includes_googles_reason():
    provider = make_provider(
        lambda r: httpx.Response(
            400,
            json={
                "error": {"status": "INVALID_ARGUMENT", "message": "Bad  seed\nvalue"}
            },
        )
    )

    with pytest.raises(
        ProviderResponseError, match=r"400: INVALID_ARGUMENT \(Bad seed value\)"
    ):
        provider.generate("x")


def test_rejection_without_json_body_still_has_the_status():
    provider = make_provider(lambda r: httpx.Response(503, text="<html>down</html>"))

    with pytest.raises(ProviderResponseError, match=r"status 503$"):
        provider.generate("x")


@pytest.mark.parametrize(
    "body",
    [
        {"promptFeedback": "blocked"},
        {"candidates": [{"content": {"parts": {"text": "not a list"}}}]},
    ],
)
def test_odd_reply_shapes_are_provider_errors(body):
    with pytest.raises(ProviderResponseError):
        make_provider(lambda r: httpx.Response(200, json=body)).generate("x")


@pytest.mark.parametrize(
    ("raised", "message"),
    [
        (httpx.ConnectError, "Cannot reach the Gemini API"),
        (httpx.RemoteProtocolError, "failed: RemoteProtocolError"),
    ],
)
def test_network_failures_are_provider_unavailable(raised, message):
    def handler(request):
        raise raised("boom", request=request)

    with pytest.raises(ProviderUnavailable, match=message):
        make_provider(handler).generate("x")


def test_reply_that_is_not_json_is_an_error():
    provider = make_provider(lambda r: httpx.Response(200, text="<html>oops</html>"))

    with pytest.raises(ProviderResponseError, match="not JSON"):
        provider.generate("x")


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ({}, r"status 500$"),
        ({"status": "INTERNAL"}, r"status 500: INTERNAL$"),
    ],
)
def test_rejection_reason_is_shown_only_when_google_gives_one(error, expected):
    provider = make_provider(lambda r: httpx.Response(500, json={"error": error}))

    with pytest.raises(ProviderResponseError, match=expected):
        provider.generate("x")
