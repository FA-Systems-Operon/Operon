# AI contribution: 50% or more AI-generated
"""Task #222: token and cost limits per run and per month.

The model is faked (no Ollama in CI). Every refused run must fail visibly with
a reason for staff, save no draft, and not be retried.
"""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError
from tests.test_onboarding_jobs import (
    combined_draft,
    get_job,
    start_draft,
    version_count,
)
from tests.test_run_metadata import TokenReportingModel, unsupported_draft

from src import onboarding_jobs
from src.ai.gemini import GeminiProvider
from src.ai.limits import TokenLimitedProvider
from src.ai.ollama import OllamaProvider
from src.ai.provider import (
    ModelResponse,
    ProviderResponseError,
    ProviderTimeout,
    UsageLimitExceeded,
    get_provider,
)
from src.config import Settings, settings
from src.db import SessionLocal
from src.models import OnboardingJob, OnboardingJobRun
from src.onboarding_jobs import check_monthly_limits, run_cost, run_next_job

# TokenReportingModel answers 1,000 prompt + 300 output tokens per call.
PER_CALL = 1300


@pytest.fixture
def model(monkeypatch):
    def install(provider):
        monkeypatch.setattr("src.onboarding_jobs.get_provider", lambda: provider)
        return provider

    return install


@pytest.fixture
def limits(monkeypatch):
    """Set limits for one test; everything not given is off."""

    def set_limits(**values):
        defaults = {
            "AI_RUN_MAX_TOKENS": 0,
            "AI_MONTHLY_MAX_TOKENS": 0,
            "AI_MONTHLY_BUDGET_USD": 0.0,
            "AI_PRICE_INPUT_PER_MTOK_USD": 0.0,
            "AI_PRICE_OUTPUT_PER_MTOK_USD": 0.0,
        }
        for name, value in {**defaults, **values}.items():
            monkeypatch.setattr(settings, name, value)

    return set_limits


class CountingModel(TokenReportingModel):
    """TokenReportingModel that also counts how often it was called."""

    def __init__(self, *replies, **counts):
        super().__init__(*replies, **counts)
        self.calls = 0

    def generate(self, prompt, **kwargs):
        self.calls += 1
        return super().generate(prompt, **kwargs)


def runs(db, job_id=None):
    query = select(OnboardingJobRun).order_by(OnboardingJobRun.attempt)
    if job_id is not None:
        query = query.where(OnboardingJobRun.job_id == job_id)
    return db.scalars(query).all()


def add_spent_run(db, job_id, *, tokens=0, cost=None, finished_at=None):
    """A past run that already spent tokens (and money) this month."""
    db.add(
        OnboardingJobRun(
            job_id=job_id,
            attempt=1,
            outcome="succeeded",
            finished_at=finished_at or datetime.now(UTC),
            model_calls=1,
            prompt_tokens=tokens,
            output_tokens=0,
            cost_usd=cost,
        )
    )
    db.flush()


def an_earlier_job(client, demo_client, model, db):
    """A finished job, so past runs have a job to belong to."""
    model(TokenReportingModel(combined_draft))
    *_, job = start_draft(client, demo_client)
    assert get_job(client, demo_client, job)["status"] == "succeeded"
    return job["id"]


# --- Per-run limit --------------------------------------------------------------


def test_run_over_the_token_limit_stops_and_fails_visibly(
    client, db_session, demo_client, model, limits
):
    limits(AI_RUN_MAX_TOKENS=1000)
    model(TokenReportingModel(combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert job["error"] == (
        "This draft used 1,300 AI tokens and reached the limit of 1,000 per "
        "draft, so it was stopped. An admin can raise AI_RUN_MAX_TOKENS."
    )
    assert job["result_version_id"] is None
    assert version_count(db_session) == 0
    # Not retried: the next attempt would hit the same limit.
    assert job["attempts"] == 1
    assert job["next_attempt_at"] is None
    # The tokens were still spent, so they are recorded.
    [run] = runs(db_session)
    assert (run.outcome, run.model_calls, run.prompt_tokens, run.output_tokens) == (
        "failed",
        1,
        1000,
        300,
    )


def test_repair_call_is_allowed_while_the_run_stays_under_the_limit(
    client, demo_client, model, limits
):
    limits(AI_RUN_MAX_TOKENS=2 * PER_CALL)
    model(TokenReportingModel(unsupported_draft, combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "succeeded"
    assert job["model_calls"] == 2


def test_repair_call_that_goes_over_the_limit_saves_no_draft(
    client, db_session, demo_client, model, limits
):
    limits(AI_RUN_MAX_TOKENS=2 * PER_CALL - 1)
    model(TokenReportingModel(unsupported_draft, combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert "used 2,600 AI tokens and reached the limit of 2,599" in job["error"]
    assert version_count(db_session) == 0
    assert job["model_calls"] == 2


def test_no_call_is_made_once_the_run_has_used_its_tokens(
    client, demo_client, model, limits
):
    # The first reply uses exactly the limit and fails validation; the repair
    # call is refused before it reaches the model.
    limits(AI_RUN_MAX_TOKENS=PER_CALL)
    fake = model(CountingModel(unsupported_draft, combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert fake.calls == 1
    assert job["error"].startswith(
        "This draft used 1,300 AI tokens and reached the limit of 1,300"
    )


def test_run_limit_zero_means_no_limit(client, demo_client, model, limits):
    limits(AI_RUN_MAX_TOKENS=0)
    model(TokenReportingModel(combined_draft, prompt_tokens=10**6))

    *_, job = start_draft(client, demo_client)

    assert get_job(client, demo_client, job)["status"] == "succeeded"


def test_replies_without_token_counts_cannot_be_counted_and_continue():
    class NoCounts:
        def generate(self, prompt, **kwargs):
            return ModelResponse("ok", "fake", "m", 1)

    provider = TokenLimitedProvider(NoCounts(), max_tokens=1)

    for _ in range(3):
        assert provider.generate("x").text == "ok"
    assert provider.used == 0


# --- Monthly limits -------------------------------------------------------------


def test_run_after_the_monthly_tokens_are_used_up_is_refused(
    client, db_session, demo_client, model, limits
):
    earlier = an_earlier_job(client, demo_client, model, db_session)
    db_session.execute(OnboardingJobRun.__table__.delete())
    add_spent_run(db_session, earlier, tokens=5000)
    limits(AI_MONTHLY_MAX_TOKENS=5000)
    fake = model(CountingModel(combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    month = datetime.now(UTC)
    next_month = (month.replace(day=1) + timedelta(days=32)).replace(day=1)
    assert job["status"] == "failed"
    assert job["error"] == (
        f"This month's AI token limit is used up (5,000 of 5,000 tokens since "
        f"{month:%B} 1). New drafts can start again on {next_month:%B} 1, "
        "or an admin can raise AI_MONTHLY_MAX_TOKENS."
    )
    # Refused before any model call: nothing spent, nothing recorded.
    assert fake.calls == 0
    assert job["model_calls"] == 0
    assert runs(db_session, job["id"]) == []
    assert job["attempts"] == 1 and job["next_attempt_at"] is None


def test_runs_below_the_monthly_limit_still_start(
    client, db_session, demo_client, model, limits
):
    earlier = an_earlier_job(client, demo_client, model, db_session)
    db_session.execute(OnboardingJobRun.__table__.delete())
    add_spent_run(db_session, earlier, tokens=4999)
    limits(AI_MONTHLY_MAX_TOKENS=5000)
    model(TokenReportingModel(combined_draft))

    *_, job = start_draft(client, demo_client)

    assert get_job(client, demo_client, job)["status"] == "succeeded"


def test_last_months_runs_do_not_count(db_session, limits, client, demo_client, model):
    earlier = an_earlier_job(client, demo_client, model, db_session)
    db_session.execute(OnboardingJobRun.__table__.delete())
    now = datetime(2026, 12, 14, 12, tzinfo=UTC)
    add_spent_run(
        db_session,
        earlier,
        tokens=10**6,
        finished_at=datetime(2026, 11, 30, 23, tzinfo=UTC),
    )
    limits(AI_MONTHLY_MAX_TOKENS=1000)

    check_monthly_limits(db_session, now=now)  # no error


def test_run_after_the_monthly_budget_is_used_up_is_refused(
    client, db_session, demo_client, model, limits
):
    earlier = an_earlier_job(client, demo_client, model, db_session)
    db_session.execute(OnboardingJobRun.__table__.delete())
    add_spent_run(db_session, earlier, tokens=0, cost=10.0)
    limits(AI_MONTHLY_BUDGET_USD=10.0)
    model(TokenReportingModel(combined_draft))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert "This month's AI budget is used up ($10.00 of $10.00 since" in job["error"]
    assert "AI_MONTHLY_BUDGET_USD" in job["error"]
    assert version_count(db_session) == 1  # only the earlier job's draft


def test_each_run_records_its_estimated_cost(
    client, db_session, demo_client, model, limits
):
    limits(AI_PRICE_INPUT_PER_MTOK_USD=0.30, AI_PRICE_OUTPUT_PER_MTOK_USD=2.50)
    model(TokenReportingModel(combined_draft))

    *_, job = start_draft(client, demo_client)

    [run] = runs(db_session, job["id"])
    assert run.cost_usd == pytest.approx((1000 * 0.30 + 300 * 2.50) / 1_000_000)


def test_cost_is_unknown_without_token_counts(limits):
    limits(AI_PRICE_INPUT_PER_MTOK_USD=1.0, AI_PRICE_OUTPUT_PER_MTOK_USD=1.0)

    assert run_cost(None, 300) is None
    assert run_cost(1_000_000, 0) == 1.0


def test_monthly_limits_off_by_default_make_no_query(limits):
    limits()

    check_monthly_limits(db=None)  # would fail if it touched the database


# --- Every attempt counts (Ana's review of #284) -----------------------------------


def test_retried_attempts_each_keep_their_own_run_record(
    client, db_session, demo_client, model, limits, monkeypatch, storage
):
    """The job row only keeps the latest attempt; the run records keep them all."""
    limits()
    monkeypatch.setattr(settings, "JOB_RETRY_DELAY_SECONDS", 0)

    class TimesOutOnRepairOnce(TokenReportingModel):
        calls = 0

        def generate(self, prompt, **kwargs):
            self.calls += 1
            if self.calls == 2:
                raise ProviderTimeout("slow")
            return super().generate(prompt, **kwargs)

    # Attempt 1: invalid reply (1,300 tokens), then the repair call times out.
    # Attempt 2: invalid reply, then a valid repair (2,600 tokens).
    model(TimesOutOnRepairOnce(unsupported_draft, unsupported_draft, combined_draft))

    *_, job = start_draft(client, demo_client)
    assert get_job(client, demo_client, job)["status"] == "pending"
    assert run_next_job(storage) is True

    job = get_job(client, demo_client, job)
    assert job["status"] == "succeeded"
    assert [
        (r.attempt, r.outcome, r.model_calls) for r in runs(db_session, job["id"])
    ] == [
        (1, "retrying", 1),
        (2, "succeeded", 2),
    ]
    month_total = db_session.scalar(
        select(
            func.sum(OnboardingJobRun.prompt_tokens + OnboardingJobRun.output_tokens)
        )
    )
    assert month_total == 3 * PER_CALL  # the job row alone would say 2,600


def test_a_run_without_model_calls_records_nothing(
    client, db_session, demo_client, model, limits, monkeypatch
):
    limits()
    monkeypatch.setattr(settings, "AI_PROVIDER", "unknown")
    monkeypatch.setattr("src.onboarding_jobs.get_provider", get_provider)

    *_, job = start_draft(client, demo_client)

    assert get_job(client, demo_client, job)["status"] == "failed"
    assert runs(db_session, job["id"]) == []


# --- Cap on one reply ----------------------------------------------------------------


def ollama(body, seen):
    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OllamaProvider(
        base_url="http://x", model="m", client=client, max_output_tokens=8000
    )


def test_ollama_caps_each_reply_and_reports_a_cut_off_reply():
    seen = []
    ollama({"response": "{}", "done_reason": "stop"}, seen).generate("x")
    assert seen[0]["options"]["num_predict"] == 8000

    with pytest.raises(UsageLimitExceeded, match="8,000-token limit per reply"):
        ollama({"response": '{"name": "Ma', "done_reason": "length"}, []).generate("x")


def test_ollama_without_a_cap_sends_none():
    seen = []
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: (
                seen.append(json.loads(r.content))
                or httpx.Response(200, json={"response": "ok"})
            )
        )
    )
    OllamaProvider(base_url="http://x", model="m", client=client).generate("x")
    assert "num_predict" not in seen[0]["options"]


def test_gemini_caps_each_reply_and_reports_a_cut_off_reply():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": [{"text": '{"na'}]},
                        "finishReason": "MAX_TOKENS",
                    }
                ]
            },
        )

    provider = GeminiProvider(
        api_key="k",
        model="g",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
        max_output_tokens=500,
    )

    with pytest.raises(UsageLimitExceeded, match="500-token limit per reply"):
        provider.generate("x")
    assert seen[0]["generationConfig"]["maxOutputTokens"] == 500


def test_get_provider_passes_the_reply_cap(monkeypatch):
    monkeypatch.setattr(settings, "AI_PROVIDER", "ollama")
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "m")
    monkeypatch.setattr(settings, "AI_MAX_OUTPUT_TOKENS", 1234)

    assert get_provider().inner.max_output_tokens == 1234


# --- Settings -----------------------------------------------------------------------


def test_defaults_stop_runaways_but_not_normal_drafts(monkeypatch):
    for name in (
        "AI_MAX_OUTPUT_TOKENS",
        "AI_RUN_MAX_TOKENS",
        "AI_MONTHLY_MAX_TOKENS",
        "AI_MONTHLY_BUDGET_USD",
    ):
        monkeypatch.delenv(name, raising=False)

    defaults = Settings()

    assert defaults.AI_MAX_OUTPUT_TOKENS == 8000
    assert defaults.AI_RUN_MAX_TOKENS == 20000
    assert defaults.AI_MONTHLY_MAX_TOKENS == 0
    assert defaults.AI_MONTHLY_BUDGET_USD == 0


@pytest.mark.parametrize("name", ["AI_RUN_MAX_TOKENS", "AI_MONTHLY_BUDGET_USD"])
def test_negative_limits_are_rejected_at_startup(monkeypatch, name):
    monkeypatch.setenv(name, "-1")

    with pytest.raises(ValueError, match=f"{name} must be 0"):
        Settings()


def test_usage_limit_errors_are_not_retried():
    assert onboarding_jobs._is_retryable(UsageLimitExceeded("limit")) is False
    assert onboarding_jobs._describe(UsageLimitExceeded("Use less.")) == "Use less."


def test_gemini_with_a_cap_still_reports_a_blocked_reply_normally():
    provider = GeminiProvider(
        api_key="k",
        model="g",
        client=httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, json={"promptFeedback": {"blockReason": "SAFETY"}}
                )
            )
        ),
        max_output_tokens=500,
    )

    with pytest.raises(ProviderResponseError, match="block reason: SAFETY"):
        provider.generate("x")


def test_run_that_lost_its_claim_still_counts_its_tokens(
    client, db_session, demo_client, model, limits
):
    """The draft is discarded, but the model was paid for."""
    limits()

    class ClaimedByAnotherRunner(TokenReportingModel):
        def generate(self, prompt, **kwargs):
            with SessionLocal() as other:
                other.execute(
                    update(OnboardingJob).values(attempts=OnboardingJob.attempts + 1)
                )
                other.commit()
            return super().generate(prompt, **kwargs)

    model(ClaimedByAnotherRunner(combined_draft))

    *_, job = start_draft(client, demo_client)

    assert version_count(db_session) == 0
    [run] = runs(db_session, job["id"])
    assert (run.attempt, run.outcome) == (1, "failed")
    assert run.prompt_tokens + run.output_tokens == PER_CALL


def test_run_record_that_cannot_be_saved_is_logged_not_raised(caplog):
    class BrokenSession:
        rolled_back = False

        def add(self, row):
            raise OperationalError("insert", {}, Exception("database is down"))

        def rollback(self):
            self.rolled_back = True

    recorder = onboarding_jobs.RecordingProvider(None)
    recorder.responses.append(ModelResponse("x", "fake", "m", 1, 10, 5))
    db = BrokenSession()

    onboarding_jobs._save_run(db, "job-1", 1, recorder, "failed")

    assert db.rolled_back is True
    assert "Could not save the run record of onboarding job job-1" in caplog.text


# --- Found by the live acceptance run (#223) -------------------------------------------


def test_cut_off_reply_still_counts_its_tokens(
    client, db_session, demo_client, model, limits
):
    """The reply is useless, but the model was paid for."""
    limits(AI_PRICE_OUTPUT_PER_MTOK_USD=2.50)
    body = {
        "response": '{"name": "Ma',
        "done_reason": "length",
        "prompt_eval_count": 969,
        "eval_count": 50,
    }
    model(ollama(body, []))

    *_, job = start_draft(client, demo_client)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert "was cut off" in job["error"]
    assert (job["model_calls"], job["prompt_tokens"], job["output_tokens"]) == (
        1,
        969,
        50,
    )
    assert version_count(db_session) == 0
    [run] = runs(db_session, job["id"])
    assert (run.outcome, run.prompt_tokens, run.output_tokens) == ("failed", 969, 50)
    assert run.cost_usd == pytest.approx(50 * 2.50 / 1_000_000)


def test_gemini_cut_off_while_thinking_reports_the_tokens_it_spent():
    """Thinking can use up the whole cap, so there is no text and no answer count."""
    body = {
        "candidates": [{"content": {}, "finishReason": "MAX_TOKENS"}],
        "usageMetadata": {"promptTokenCount": 900, "thoughtsTokenCount": 500},
    }
    provider = GeminiProvider(
        api_key="k",
        model="g",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))
        ),
        max_output_tokens=500,
    )

    with pytest.raises(UsageLimitExceeded) as caught:
        provider.generate("x")

    spent = caught.value.response
    assert (spent.prompt_tokens, spent.output_tokens) == (900, 500)


@pytest.mark.parametrize(
    ("amount", "text"),
    [(1250.5, "$1,250.50"), (1, "$1.00"), (0.002695, "$0.0027"), (0.001, "$0.0010")],
)
def test_small_amounts_are_not_shown_as_zero(amount, text):
    assert onboarding_jobs._dollars(amount) == text


class CountsTokens:
    calls = 0

    def generate(self, prompt, **kwargs):
        self.calls += 1
        return ModelResponse("ok", "fake", "m", 1, 500, 100)


# --- Ana's review of #313 --------------------------------------------------------------


def gemini(body):
    return GeminiProvider(
        api_key="k",
        model="g",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))
        ),
        max_output_tokens=500,
    )


BLOCKED_PROMPT = {"promptFeedback": {"blockReason": "SAFETY"}}
BLOCKED_REPLY = {"candidates": [{"finishReason": "SAFETY"}]}
EMPTY_REPLY = {"candidates": [{"content": {"parts": []}, "finishReason": "STOP"}]}


@pytest.mark.parametrize("body", [BLOCKED_PROMPT, BLOCKED_REPLY, EMPTY_REPLY])
def test_every_attempt_at_a_reply_without_text_is_counted(
    client, db_session, demo_client, model, limits, monkeypatch, storage, body
):
    """Each try is paid for: 4 attempts must leave 4 run records, not 0."""
    limits(AI_PRICE_INPUT_PER_MTOK_USD=0.30, AI_PRICE_OUTPUT_PER_MTOK_USD=2.50)
    monkeypatch.setattr(settings, "JOB_RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(settings, "JOB_RETRY_ATTEMPTS", 3)
    model(gemini({**body, "usageMetadata": {"promptTokenCount": 900}}))

    *_, job = start_draft(client, demo_client)
    while run_next_job(storage):
        pass

    job = get_job(client, demo_client, job)
    assert (job["status"], job["attempts"]) == ("failed", 4)
    records = runs(db_session, job["id"])
    assert [(r.attempt, r.outcome) for r in records] == [
        (1, "retrying"),
        (2, "retrying"),
        (3, "retrying"),
        (4, "failed"),
    ]
    assert {(r.prompt_tokens, r.output_tokens) for r in records} == {(900, 0)}
    assert records[0].cost_usd == pytest.approx(900 * 0.30 / 1_000_000)
    assert version_count(db_session) == 0


def test_blocked_replies_use_up_the_monthly_limit(
    client, demo_client, model, limits, monkeypatch, storage
):
    """Retries stop as soon as the month is used up."""
    limits(AI_MONTHLY_MAX_TOKENS=1500)
    monkeypatch.setattr(settings, "JOB_RETRY_DELAY_SECONDS", 0)
    model(gemini({**BLOCKED_REPLY, "usageMetadata": {"promptTokenCount": 900}}))

    *_, job = start_draft(client, demo_client)
    while run_next_job(storage):
        pass

    job = get_job(client, demo_client, job)
    assert (job["status"], job["attempts"]) == ("failed", 3)
    assert "limit is used up (1,800 of 1,500 tokens" in job["error"]


def test_blocked_reply_with_thinking_counts_the_thinking():
    usage = {"promptTokenCount": 900, "thoughtsTokenCount": 70}

    with pytest.raises(ProviderResponseError) as caught:
        gemini({**BLOCKED_REPLY, "usageMetadata": usage}).generate("x")

    spent = caught.value.response
    assert (spent.prompt_tokens, spent.output_tokens) == (900, 70)


def test_blocked_reply_without_usage_has_nothing_to_count():
    with pytest.raises(ProviderResponseError) as caught:
        gemini(BLOCKED_REPLY).generate("x")

    assert caught.value.response is None


@pytest.mark.parametrize(
    "prices",
    [
        {},
        {"AI_PRICE_INPUT_PER_MTOK_USD": "0.30"},
        {"AI_PRICE_OUTPUT_PER_MTOK_USD": "2.50"},
    ],
)
def test_budget_without_both_prices_is_rejected_at_startup(monkeypatch, prices):
    """A missing price makes runs look free or too cheap."""
    for name in ("AI_PRICE_INPUT_PER_MTOK_USD", "AI_PRICE_OUTPUT_PER_MTOK_USD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", "10")
    for name, value in prices.items():
        monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match="AI_MONTHLY_BUDGET_USD needs the model's"):
        Settings()


def test_budget_with_both_prices_is_accepted(monkeypatch):
    monkeypatch.setenv("AI_MONTHLY_BUDGET_USD", "10")
    monkeypatch.setenv("AI_PRICE_INPUT_PER_MTOK_USD", "0.30")
    monkeypatch.setenv("AI_PRICE_OUTPUT_PER_MTOK_USD", "2.50")

    assert Settings().AI_MONTHLY_BUDGET_USD == 10


def test_oversized_document_is_refused_before_the_first_call(
    client, db_session, demo_client, model, limits
):
    limits(AI_RUN_MAX_TOKENS=20_000)
    fake = model(CountingModel(combined_draft))

    *_, job = start_draft(client, demo_client, transcript="Long call. " * 10_000)

    job = get_job(client, demo_client, job)
    assert job["status"] == "failed"
    assert "over the limit of 20,000 per draft" in job["error"]
    assert "stopped before the AI call. Use shorter documents" in job["error"]
    assert fake.calls == 0
    assert runs(db_session, job["id"]) == []
    assert job["attempts"] == 1


def test_prompt_estimate_adds_to_what_the_run_already_used():
    provider = TokenLimitedProvider(CountsTokens(), max_tokens=1000)

    provider.generate("x" * 500)  # 100 estimated, 600 reported
    with pytest.raises(UsageLimitExceeded, match="about 1,001 AI tokens or more"):
        provider.generate("x" * 2005)  # 600 + 401

    assert provider.inner.calls == 1
