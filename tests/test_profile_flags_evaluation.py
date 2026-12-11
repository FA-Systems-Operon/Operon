"""The optional model evaluation must distinguish success, mismatch and outage."""

import json
import runpy

import pytest
from scripts import evaluate_profile_flags as evaluation

from src.ai.provider import ModelResponse, ProviderConfigError, ProviderUnavailable


@pytest.mark.parametrize(
    "mode", ["correct", "missed_conflict", "invalid_output", "unavailable"]
)
def test_evaluation_records_observed_results_and_exit_status(monkeypatch, capsys, mode):
    cases = json.loads(
        (evaluation.ROOT / "tests/fixtures/onboarding_flags/cases.json").read_text()
    )

    class Provider:
        def generate(self, prompt, *, json_output, output_schema):
            assert json_output
            if mode == "unavailable":
                raise ProviderUnavailable("offline")
            sources = json.loads(prompt.split("Source documents (JSON):\n", 1)[1])
            documents = {source["kind"]: source["text"] for source in sources}
            case = next(case for case in cases if case["documents"] == documents)
            from tests.test_profile_flags_acceptance import bind_documents

            payload = bind_documents(
                case["reply"],
                {source["kind"]: source["document_id"] for source in sources},
            )
            assert output_schema["required"]
            if mode == "missed_conflict":
                payload["conflicts"] = []
            text = "invalid JSON" if mode == "invalid_output" else json.dumps(payload)
            return ModelResponse(text, "fake", "evaluation-test", 1)

    monkeypatch.setattr(evaluation, "load_cases", lambda: cases)
    monkeypatch.setattr(evaluation, "get_provider", lambda: Provider())
    code = evaluation.main()
    report = json.loads(capsys.readouterr().out)
    assert code == (0 if mode == "correct" else 1)
    assert report["passed"] is (mode == "correct")
    assert len(report["cases"]) == 5
    assert all(
        case["model_calls"] == (2 if mode == "invalid_output" else 1)
        for case in report["cases"]
    )
    if mode == "missed_conflict":
        assert report["cases"][0]["missed_conflicts"] == ["email"]
        assert report["cases"][0]["alternative_values_match"] is False
        assert report["cases"][2]["passed"] is True
    elif mode in {"invalid_output", "unavailable"}:
        assert all("error" in case for case in report["cases"])
    else:
        assert all(len(case["prompt_sha256"]) == 64 for case in report["cases"])
        assert all(case["model"] == "evaluation-test" for case in report["cases"])


def test_missing_provider_configuration_is_reported_as_unavailable(monkeypatch, capsys):
    def unconfigured():
        raise ProviderConfigError("no model")

    monkeypatch.setattr(evaluation, "get_provider", unconfigured)
    assert evaluation.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "unavailable"
    assert report["error"] == "ProviderConfigError"
    assert report["cases"] == []


def test_command_entrypoint_reports_unavailable_provider(monkeypatch, capsys):
    def unconfigured():
        raise ProviderConfigError("no model")

    monkeypatch.setattr("src.ai.provider.get_provider", unconfigured)
    with pytest.raises(SystemExit) as error:
        runpy.run_path(
            str(evaluation.ROOT / "scripts/evaluate_profile_flags.py"),
            run_name="__main__",
        )
    assert error.value.code == 1
    assert json.loads(capsys.readouterr().out)["status"] == "unavailable"


def test_fixed_evaluation_set_includes_independent_prose_and_formatting_cases():
    cases = evaluation.load_cases()
    assert len(cases) == 12
    assert {case["id"] for case in cases} >= {
        "different_client_names",
        "nickname",
        "business_suffix",
        "phone_conflict_prose",
        "equivalent_phone_formatting",
        "intake_adds_no_information",
        "phone_conflict_without_business_number",
    }


def test_evaluation_reports_token_totals_and_waits_between_cases(monkeypatch, capsys):
    """#221 needs tokens per case for cost per draft, and pacing for rate limits."""
    cases = json.loads(
        (evaluation.ROOT / "tests/fixtures/onboarding_flags/cases.json").read_text()
    )[:2]

    class Provider:
        def generate(self, prompt, *, json_output, output_schema):
            # Invalid output, so each case makes the first call plus the repair.
            return ModelResponse("invalid JSON", "fake", "m", 1, 100, 20)

    waits = []
    monkeypatch.setattr(evaluation, "load_cases", lambda: cases)
    monkeypatch.setattr(evaluation, "get_provider", lambda: Provider())
    monkeypatch.setattr(evaluation.time, "sleep", waits.append)
    monkeypatch.setenv("EVAL_DELAY_SECONDS", "4")

    evaluation.main()
    report = json.loads(capsys.readouterr().out)

    assert [(c["prompt_tokens"], c["output_tokens"]) for c in report["cases"]] == [
        (200, 40),
        (200, 40),
    ]
    # Only between cases, not before the first one.
    assert waits == [4.0]


def test_token_total_is_none_if_any_call_did_not_report():
    assert evaluation._total([10, None]) is None
    assert evaluation._total([10, 5]) == 15


def test_temporary_errors_are_retried_once_and_details_recorded(monkeypatch, capsys):
    from src.ai.provider import ProviderResponseError

    cases = json.loads(
        (evaluation.ROOT / "tests/fixtures/onboarding_flags/cases.json").read_text()
    )[:2]
    calls = []

    class Provider:
        def generate(self, prompt, *, json_output, output_schema):
            calls.append(prompt)
            if len(calls) == 1:
                raise ProviderUnavailable("dropped")
            raise ProviderResponseError("Gemini rejected: 400 BAD", status_code=400)

    waits = []
    monkeypatch.setattr(evaluation, "load_cases", lambda: cases)
    monkeypatch.setattr(evaluation, "get_provider", lambda: Provider())
    monkeypatch.setattr(evaluation.time, "sleep", waits.append)
    monkeypatch.setenv("EVAL_RETRY_SECONDS", "30")

    evaluation.main()
    report = json.loads(capsys.readouterr().out)

    # Case 1: dropped, retried after 30 s, then a 400 (not retried). Case 2: a 400.
    assert len(calls) == 3
    assert waits == [30.0]
    # Every call the provider received is counted, the retry included.
    assert [c["model_calls"] for c in report["cases"]] == [2, 1]
    assert [c["error_detail"] for c in report["cases"]] == [
        "Gemini rejected: 400 BAD"
    ] * 2


def test_without_retry_setting_errors_are_not_retried(monkeypatch, capsys):
    cases = json.loads(
        (evaluation.ROOT / "tests/fixtures/onboarding_flags/cases.json").read_text()
    )[:1]
    calls = []

    class Provider:
        def generate(self, prompt, *, json_output, output_schema):
            calls.append(prompt)
            raise ProviderUnavailable("dropped")

    monkeypatch.setattr(evaluation, "load_cases", lambda: cases)
    monkeypatch.setattr(evaluation, "get_provider", lambda: Provider())
    monkeypatch.delenv("EVAL_RETRY_SECONDS", raising=False)

    evaluation.main()

    assert len(calls) == 1


def test_successful_retry_counts_both_calls(monkeypatch, capsys):
    """2Nony3's case on #288: the first call fails, the retry answers."""
    cases = json.loads(
        (evaluation.ROOT / "tests/fixtures/onboarding_flags/cases.json").read_text()
    )[:1]
    calls = []

    class Provider:
        def generate(self, prompt, *, json_output, output_schema):
            calls.append(prompt)
            if len(calls) == 1:
                raise ProviderUnavailable("dropped")
            # The retried reply is invalid, so the repair call runs as well.
            return ModelResponse("invalid JSON", "fake", "m", 1, 100, 20)

    monkeypatch.setattr(evaluation, "load_cases", lambda: cases)
    monkeypatch.setattr(evaluation, "get_provider", lambda: Provider())
    monkeypatch.setattr(evaluation.time, "sleep", lambda seconds: None)
    monkeypatch.setenv("EVAL_RETRY_SECONDS", "30")

    evaluation.main()
    case = json.loads(capsys.readouterr().out)["cases"][0]

    # Failed call + retry + repair: three calls received, three counted.
    assert len(calls) == 3
    assert case["model_calls"] == 3
    assert len(case["attempt_prompt_sha256"]) == 3
