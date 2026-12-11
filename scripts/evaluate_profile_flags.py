"""Run the #49 synthetic cases against the configured provider, outside CI.

PYTHONPATH=backend .venv/bin/python scripts/evaluate_profile_flags.py > /tmp/flags-evaluation.json
Set EVAL_DELAY_SECONDS to pause between cases and EVAL_RETRY_SECONDS to retry a
rate-limited or dropped call once (managed models, #221).
Only synthetic documents are sent. Nonzero exit means errors or answer-key mismatches.
A passing report is a small regression sample, not a general accuracy guarantee.
"""

import hashlib
import json
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from src.ai.provider import (
    ModelProvider,
    ModelResponse,
    ProviderError,
    ProviderUnavailable,
    get_provider,
)
from src.ai.source_prompt import (
    SourceInput,
    build_source_profile_prompt,
    generate_source_profile,
    source_profile_schema,
)

ROOT = Path(__file__).resolve().parents[1]


def load_cases() -> list[dict]:
    directory = ROOT / "tests/fixtures/onboarding_flags"
    return [
        case
        for filename in ("cases.json", "additional_cases.json")
        for case in json.loads((directory / filename).read_text())
    ]


class EvaluationProvider:
    """Observe the production generation path without replacing its behavior."""

    def __init__(self, provider: ModelProvider):
        self.provider = provider
        self.responses: list[ModelResponse] = []
        self.prompt_hashes: list[str] = []

    def generate(self, prompt: str, **kwargs) -> ModelResponse:
        self.prompt_hashes.append(hashlib.sha256(prompt.encode()).hexdigest())
        try:
            response = self.provider.generate(prompt, **kwargs)
        except ProviderError as error:
            # A managed model's rate limit or a dropped connection says nothing
            # about quality: with EVAL_RETRY_SECONDS set, wait and try once more.
            wait = float(os.getenv("EVAL_RETRY_SECONDS", "0"))
            if not wait or not _is_temporary(error):
                raise
            time.sleep(wait)
            # The retry is a second model call, so it counts in model_calls too.
            self.prompt_hashes.append(self.prompt_hashes[-1])
            response = self.provider.generate(prompt, **kwargs)
        self.responses.append(response)
        return response


def _is_temporary(error: ProviderError) -> bool:
    if isinstance(error, ProviderUnavailable):
        return True
    status = getattr(error, "status_code", None)
    return status == 429 or (isinstance(status, int) and status >= 500)


def main() -> int:
    cases = load_cases()
    report = {
        "evaluated_at": datetime.now(UTC).isoformat(),
        "status": "completed",
        "cases": [],
    }
    try:
        provider = get_provider()
    except ProviderError as error:
        report.update(status="unavailable", error=type(error).__name__)
        print(json.dumps(report, indent=2))
        return 1
    delay = float(os.getenv("EVAL_DELAY_SECONDS", "0"))
    for index, case in enumerate(cases):
        if index and delay:
            time.sleep(delay)
        sources = [
            SourceInput(
                document_id=str(
                    uuid.uuid5(uuid.NAMESPACE_URL, case["id"] + "/" + kind)
                ),
                kind=kind,
                text=text,
            )
            for kind, text in case["documents"].items()
        ]
        client_name = case.get("client_name")
        prompt = build_source_profile_prompt(sources)
        observed = EvaluationProvider(provider)
        result = {
            "case": case["id"],
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "expected": case["expected"],
            "sources": [source.model_dump() for source in sources],
            "schema_sha256": hashlib.sha256(
                json.dumps(source_profile_schema(sources), sort_keys=True).encode()
            ).hexdigest(),
        }
        try:
            draft = generate_source_profile(sources, observed, client_name=client_name)
            actual_missing = set(draft.assessment.missing_fields)
            actual_conflicts = {conflict.field for conflict in draft.conflicts}
            expected_missing = set(case["expected"]["missing_fields"])
            expected_conflicts = set(case["expected"]["conflict_fields"])
            result.update(
                missed_missing=sorted(expected_missing - actual_missing),
                false_missing=sorted(actual_missing - expected_missing),
                missed_conflicts=sorted(expected_conflicts - actual_conflicts),
                false_conflicts=sorted(actual_conflicts - expected_conflicts),
                draft=draft.model_dump(),
            )
            actual_values = {
                conflict.field: sorted(
                    alternative.value for alternative in conflict.alternatives
                )
                for conflict in draft.conflicts
            }
            expected_values = case["expected"].get("conflict_values", {})
            if case["expected"].get("email_values"):
                expected_values = {"email": case["expected"]["email_values"]}
            accepted_values = [
                expected_values,
                *case["expected"].get("other_valid_conflict_values", []),
            ]
            result["alternative_values_match"] = any(
                actual_values
                == {field: sorted(values) for field, values in option.items()}
                for option in accepted_values
            )
            result["passed"] = result["alternative_values_match"] and not any(
                result[key]
                for key in (
                    "missed_missing",
                    "false_missing",
                    "missed_conflicts",
                    "false_conflicts",
                )
            )
        except (ProviderError, ValueError) as error:
            # No raw response/error body is logged. Only controlled synthetic
            # successful drafts are included in this local report.
            result.update(passed=False, error=type(error).__name__)
            if isinstance(error, ProviderError):
                # Our own message (status and reason), never a document or reply.
                result["error_detail"] = str(error)[:300]
        result["model_calls"] = len(observed.prompt_hashes)
        result["attempt_prompt_sha256"] = observed.prompt_hashes
        if observed.responses:
            last = observed.responses[-1]
            result.update(
                provider=last.provider,
                model=last.model,
                duration_ms=sum(
                    response.duration_ms for response in observed.responses
                ),
                # Token totals over all calls, for cost per draft (#221); None
                # when the provider didn't report them.
                prompt_tokens=_total(r.prompt_tokens for r in observed.responses),
                output_tokens=_total(r.output_tokens for r in observed.responses),
            )
        report["cases"].append(result)
    report["passed"] = all(case["passed"] for case in report["cases"])
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


def _total(counts) -> int | None:
    counts = list(counts)
    return None if any(count is None for count in counts) else sum(counts)


if __name__ == "__main__":
    raise SystemExit(main())
