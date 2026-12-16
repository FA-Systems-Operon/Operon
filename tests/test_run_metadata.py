# AI contribution: 50% or more AI-generated
"""Task #161: each onboarding run saves its model, prompt version, tokens and time.

The model is faked, so CI needs no Ollama. The Ollama tests use a mocked HTTP
transport to check that token counts are read from a real reply's shape.
"""

import json

import httpx
import pytest
from tests.test_onboarding_jobs import combined_draft, get_job, start, start_draft

from src.ai.ollama import OllamaProvider
from src.ai.provider import ModelResponse, ProviderConfigError
from src.ai.source_prompt import prompt_version

# --- Token counts from Ollama -------------------------------------------------


def ollama_replying(body: dict) -> OllamaProvider:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    return OllamaProvider(
        base_url="http://ollama.test",
        model="m",
        client=httpx.Client(transport=transport),
    )


def test_ollama_token_counts_are_saved_on_the_response():
    provider = ollama_replying(
        {"response": "{}", "prompt_eval_count": 1200, "eval_count": 340}
    )

    response = provider.generate("Hi")

    assert response.prompt_tokens == 1200
    assert response.output_tokens == 340


@pytest.mark.parametrize(
    "counts",
    [
        pytest.param({}, id="missing"),
        pytest.param({"prompt_eval_count": "12", "eval_count": None}, id="not-numbers"),
        pytest.param(
            {"prompt_eval_count": True, "eval_count": 1.5}, id="bool-and-float"
        ),
    ],
)
def test_missing_or_odd_token_counts_are_none(counts):
    response = ollama_replying({"response": "{}", **counts}).generate("Hi")

    assert response.prompt_tokens is None
    assert response.output_tokens is None


# --- Prompt version -----------------------------------------------------------


def test_prompt_version_is_stable_and_short():
    version = prompt_version()

    assert version == prompt_version()
    assert version.startswith("source-profile-")
    assert len(version) == len("source-profile-") + 12


def test_prompt_version_changes_when_the_instructions_change(monkeypatch):
    before = prompt_version()

    monkeypatch.setattr(
        "src.ai.source_prompt.REPAIR_INSTRUCTIONS", "Different repair text.\n"
    )

    assert prompt_version() != before


# --- Saved on the job ---------------------------------------------------------


def unsupported_draft(ids):
    """A draft whose goal quote isn't in the transcript, so validation rejects it."""
    draft = combined_draft(ids)
    draft["source_references"][2]["quote"] = "We want 500 bookings per day."
    return draft


class TokenReportingModel:
    """Fake model that answers with the given drafts in turn, with token counts."""

    def __init__(self, *replies, prompt_tokens=1000, output_tokens=300):
        self.replies = list(replies)
        self.prompt_tokens = prompt_tokens
        self.output_tokens = output_tokens

    def generate(self, prompt, *, system=None, json_output=False, output_schema=None):
        sources = json.loads(prompt.split("Source documents (JSON):\n", 1)[1])
        ids = {source["kind"]: source["document_id"] for source in sources}
        build_reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return ModelResponse(
            text=json.dumps(build_reply(ids)),
            provider="fake",
            model="fake-model",
            duration_ms=250,
            prompt_tokens=self.prompt_tokens,
            output_tokens=self.output_tokens,
        )


@pytest.fixture
def model(monkeypatch):
    def install(provider):
        monkeypatch.setattr("src.onboarding_jobs.get_provider", lambda: provider)
        return provider

    return install


def test_successful_run_saves_model_prompt_tokens_and_time(client, demo_client, model):
    model(TokenReportingModel(combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "succeeded"
    assert job["model_provider"] == "fake"
    assert job["model_name"] == "fake-model"
    assert job["prompt_version"] == prompt_version()
    assert job["model_calls"] == 1
    assert job["prompt_tokens"] == 1000
    assert job["output_tokens"] == 300
    assert job["model_duration_ms"] == 250


def test_repaired_run_adds_up_both_model_calls(client, demo_client, model):
    model(TokenReportingModel(unsupported_draft, combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "succeeded"
    assert job["model_calls"] == 2
    assert job["prompt_tokens"] == 2000
    assert job["output_tokens"] == 600
    assert job["model_duration_ms"] == 500


def test_failed_run_still_saves_what_the_model_was_asked(client, demo_client, model):
    model(TokenReportingModel(unsupported_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert job["model_name"] == "fake-model"
    assert job["prompt_version"] == prompt_version()
    assert job["model_calls"] == 2
    assert job["model_duration_ms"] == 500


def test_tokens_are_null_when_the_model_does_not_report_them(
    client, demo_client, model
):
    model(TokenReportingModel(combined_draft, prompt_tokens=None, output_tokens=None))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "succeeded"
    assert job["model_calls"] == 1
    assert job["prompt_tokens"] is None
    assert job["output_tokens"] is None
    assert job["model_duration_ms"] == 250


def test_run_without_a_model_answer_has_no_run_details(
    client, demo_client, monkeypatch
):
    def unconfigured():
        raise ProviderConfigError("OLLAMA_MODEL is not set.")

    monkeypatch.setattr("src.onboarding_jobs.get_provider", unconfigured)

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert job["model_calls"] == 0
    assert job["model_name"] is None
    assert job["prompt_version"] is None
    assert job["model_duration_ms"] is None


def test_starting_a_failed_pair_again_clears_its_run_details(
    client, demo_client, model, monkeypatch
):
    model(TokenReportingModel(unsupported_draft))
    transcript, intake, job = start_draft(client, demo_client)
    assert get_job(client, demo_client, job)["model_calls"] == 2
    # Queue it again without running it, to see the state right after the restart.
    monkeypatch.setattr(
        "src.routers.onboarding_jobs.run_onboarding_job", lambda *args: None
    )

    restarted = start(client, demo_client, transcript, intake).json()

    assert restarted["status"] == "pending"
    assert restarted["model_calls"] == 0
    assert restarted["model_name"] is None
    assert restarted["prompt_tokens"] is None
    assert restarted["model_duration_ms"] is None
