# AI contribution: 50% or more
"""Run the onboarding agent on a client's transcript and intake (#36, #37).

Uploading a file only saves it. Once both files are in, the client calls
POST /api/v1/clients/{client_id}/onboarding-jobs with the two document IDs (the
upload page does this from its onUploaded hook). That commits a pending
OnboardingJob pinned to exactly those two documents, before anything runs, so
a crash can't lose it. Two things then run jobs:

- a FastAPI background task started by that call, so new jobs start at once;
- a single worker thread (start_worker) that picks up pending jobs, including
  ones left behind by a crash or restart, and retries temporary failures.

Status moves pending -> running -> succeeded | failed, and back to pending when
a temporary failure is retried. Every change is committed on its own.

Claiming is recovery-safe. A runner claims a job with a conditional UPDATE that
also starts a lease and counts the attempt. If the runner dies, the lease runs
out and recover_abandoned_jobs() puts the job back to pending (or fails it once
the attempts are used up). A runner may only finish the attempt it claimed, in
the same transaction that saves the draft, so a run that lost its lease can't
save a second draft.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from src.ai.limits import TokenLimitedProvider
from src.ai.provider import (
    ModelProvider,
    ModelResponse,
    ProviderConfigError,
    ProviderError,
    UsageLimitExceeded,
    get_provider,
)
from src.ai.source_prompt import SourceInput, generate_source_profile, prompt_version
from src.audit import AuditAction, record_audit_event
from src.config import settings
from src.db import SessionLocal
from src.document_extraction import UnsupportedDocumentTypeError, extract_document
from src.models import (
    Client,
    ClientProfile,
    DocumentKind,
    ExtractedText,
    JobStatus,
    OnboardingJob,
    OnboardingJobRun,
    SourceDocument,
)
from src.profile_sources import save_source_profile
from src.storage import DocumentStorage, get_storage

log = logging.getLogger(__name__)

# Keep stored error messages short; the full traceback goes to the server log.
MAX_ERROR_LENGTH = 500


def run_onboarding_job(job_id: uuid.UUID, storage: DocumentStorage) -> None:
    """Run one job if it is pending and due. Used right after an upload.

    Never raises: every failure is recorded on the job.
    """
    # A session of its own: the request's session is closed once the response
    # has been sent, which is when background tasks run.
    with SessionLocal() as db:
        job = _claim(db, job_id)
        if job is not None:
            _execute(db, job, storage)


def run_next_job(storage: DocumentStorage) -> bool:
    """Claim and run the oldest due pending job. Returns False if there was none."""
    with SessionLocal() as db:
        # SKIP LOCKED: if another runner is claiming this row, take the next one.
        job_id = db.scalar(
            select(OnboardingJob.id)
            .where(OnboardingJob.status == JobStatus.PENDING, _is_due())
            .order_by(OnboardingJob.created_at, OnboardingJob.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job_id is None:
            db.rollback()
            return False
        job = _claim(db, job_id)
        if job is not None:
            _execute(db, job, storage)
        return True


def recover_abandoned_jobs() -> int:
    """Requeue running jobs whose lease ran out; fail them if out of attempts.

    A running job with an expired lease means its runner stopped (crash,
    restart, or a run longer than JOB_TIMEOUT_SECONDS). Returns how many
    jobs were recovered.
    """
    now = _now()
    abandoned = (
        OnboardingJob.status == JobStatus.RUNNING,
        OnboardingJob.lease_expires_at < now,
    )
    max_attempts = 1 + settings.JOB_RETRY_ATTEMPTS
    with SessionLocal() as db:
        requeued = db.execute(
            update(OnboardingJob)
            .where(*abandoned, OnboardingJob.attempts < max_attempts)
            .values(
                status=JobStatus.PENDING,
                lease_expires_at=None,
                next_attempt_at=now,
                error="Previous attempt stopped before finishing",
            )
        ).rowcount
        failed = db.execute(
            update(OnboardingJob)
            .where(*abandoned, OnboardingJob.attempts >= max_attempts)
            .values(
                status=JobStatus.FAILED,
                lease_expires_at=None,
                finished_at=now,
                error="Job stopped before finishing and has no attempts left",
            )
        ).rowcount
        db.commit()
    if requeued or failed:
        log.warning(
            "Recovered abandoned onboarding jobs: %s requeued, %s failed",
            requeued,
            failed,
        )
    return requeued + failed


def start_worker(
    storage_factory: Callable[[], DocumentStorage] = get_storage,
) -> Callable[[], None]:
    """Start the single background worker thread; returns a function to stop it.

    Each round recovers abandoned jobs, then runs due pending jobs one at a
    time until none are left, then waits JOB_POLL_SECONDS.
    """
    stop = threading.Event()

    def loop() -> None:
        storage = storage_factory()
        while not stop.is_set():
            try:
                recover_abandoned_jobs()
                while not stop.is_set() and run_next_job(storage):
                    pass
            except Exception:
                # e.g. the database is briefly unreachable; try again next round.
                log.exception("Onboarding worker round failed")
            stop.wait(settings.JOB_POLL_SECONDS)

    thread = threading.Thread(target=loop, name="onboarding-worker", daemon=True)
    thread.start()

    def stop_worker() -> None:
        stop.set()
        thread.join(timeout=settings.JOB_POLL_SECONDS + 5)

    return stop_worker


def _claim(db: Session, job_id: uuid.UUID) -> OnboardingJob | None:
    """Move a due pending job to running, or return None if it isn't one.

    The conditional UPDATE means two runners can't both claim the same attempt.
    """
    now = _now()
    claimed = db.execute(
        update(OnboardingJob)
        .where(
            OnboardingJob.id == job_id,
            OnboardingJob.status == JobStatus.PENDING,
            _is_due(now),
        )
        .values(
            status=JobStatus.RUNNING,
            attempts=OnboardingJob.attempts + 1,
            started_at=now,
            lease_expires_at=now + timedelta(seconds=settings.JOB_TIMEOUT_SECONDS),
            next_attempt_at=None,
            # A new attempt starts with no model calls of its own (#161).
            **run_fields(None),
        )
    ).rowcount
    db.commit()
    if not claimed:
        # Normal when the worker and the upload's task race for a new job.
        log.debug("Onboarding job %s is not pending and due; skipped", job_id)
        return None
    return db.get(OnboardingJob, job_id)


def _execute(db: Session, job: OnboardingJob, storage: DocumentStorage) -> None:
    """Run a claimed job and record the outcome of this attempt."""
    job_id, attempt = job.id, job.attempts
    started = time.perf_counter()
    recorder = None
    log.info("Onboarding job %s attempt %s started", job_id, attempt)
    try:
        for document_id in _document_ids(job):
            # Reuses text that was already extracted.
            extract_document(job.client_id, document_id, db, storage)
        sources = _job_sources(db, job)
        # Refuse before any model call once this month's limits are used up (#222).
        check_monthly_limits(db)
        recorder = RecordingProvider(get_provider())
        # The run's token cap sits outside the recorder, so a reply that goes
        # over the cap is still recorded as spent before the run stops.
        model = TokenLimitedProvider(recorder, settings.AI_RUN_MAX_TOKENS)
        # The model call happens outside any transaction, so no row locks
        # are held while a local model takes its time.
        client_name = db.scalar(select(Client.name).where(Client.id == job.client_id))
        draft = generate_source_profile(sources, model, client_name=client_name)
        profile = _profile_for(db, job.client_id)
        version = save_source_profile(db, profile.id, draft)
        # Same transaction as the draft: if this attempt lost its claim, the
        # rollback discards the draft too, so retries can't duplicate it.
        if not _finish_attempt(
            db,
            job_id,
            attempt,
            status=JobStatus.SUCCEEDED,
            result_version_id=version.id,
            error=None,
            finished_at=_now(),
            **run_fields(recorder),
        ):
            db.rollback()
            log.warning("Onboarding job %s lost its claim; draft discarded", job_id)
            # The draft is gone, but its tokens were spent: they still count.
            _save_run(db, job_id, attempt, recorder, "failed")
            db.commit()
            return
        _add_run(db, job_id, attempt, recorder, "succeeded")
        # Jobs queued before audit attribution may have no known actor.
        if job.initiated_by is not None:
            record_audit_event(
                db,
                actor_id=job.initiated_by,
                action=AuditAction.DRAFT_CREATED,
                object_type="client_profile",
                object_id=profile.id,
                version_id=version.id,
            )
        else:
            log.warning("Onboarding job %s has no recorded initiator for audit", job_id)
        db.commit()
        log.info(
            "Onboarding job %s attempt %s succeeded in %d ms; draft version %s",
            job_id,
            attempt,
            (time.perf_counter() - started) * 1000,
            version.id,
        )
    except Exception as error:
        db.rollback()
        # The traceback's exception messages are withheld by the log formatter
        # (src.logging_config), since they can quote model output or SQL values.
        log.exception("Onboarding job %s attempt %s failed", job_id, attempt)
        _record_failure(db, job_id, attempt, error, recorder)


def _finish_attempt(db: Session, job_id: uuid.UUID, attempt: int, **values) -> bool:
    """Update the job only if this attempt still holds the claim."""
    return bool(
        db.execute(
            update(OnboardingJob)
            .where(
                OnboardingJob.id == job_id,
                OnboardingJob.status == JobStatus.RUNNING,
                OnboardingJob.attempts == attempt,
            )
            .values(lease_expires_at=None, **values)
        ).rowcount
    )


def _record_failure(
    db: Session,
    job_id: uuid.UUID,
    attempt: int,
    error: Exception,
    recorder: "RecordingProvider | None" = None,
) -> None:
    """Schedule a retry for temporary failures with attempts left, else fail.

    `recorder` holds this attempt's model calls, so a failed run still shows
    what the model was asked and how long it took, and its tokens still count
    towards the monthly limits.
    """
    message = _describe(error)[:MAX_ERROR_LENGTH]
    now = _now()
    if _is_retryable(error) and attempt <= settings.JOB_RETRY_ATTEMPTS:
        delay = timedelta(seconds=settings.JOB_RETRY_DELAY_SECONDS * attempt)
        values = {
            "status": JobStatus.PENDING,
            "next_attempt_at": now + delay,
            "error": message,
        }
    else:
        values = {"status": JobStatus.FAILED, "finished_at": now, "error": message}
    values.update(run_fields(recorder))
    outcome = "retrying" if values["status"] == JobStatus.PENDING else "failed"
    try:
        # Spent whether or not this attempt still holds the claim.
        _add_run(db, job_id, attempt, recorder, outcome)
        if not _finish_attempt(db, job_id, attempt, **values):
            log.warning("Onboarding job %s lost its claim before failing", job_id)
        elif values["status"] == JobStatus.PENDING:
            log.warning(
                "Onboarding job %s attempt %s will retry in %ds (%s)",
                job_id,
                attempt,
                delay.total_seconds(),
                type(error).__name__,
            )
        else:
            log.error(
                "Onboarding job %s failed after attempt %s (%s)",
                job_id,
                attempt,
                type(error).__name__,
            )
        db.commit()
    except Exception:
        # Most likely the database itself is down. The lease will run out and
        # recover_abandoned_jobs() will pick the job up again.
        db.rollback()
        log.exception("Could not record failure for onboarding job %s", job_id)


def _is_retryable(error: Exception) -> bool:
    """Temporary problems worth another try; bad input or output is not."""
    # A usage limit would stop the next attempt too (#222).
    if isinstance(error, (ProviderConfigError, UsageLimitExceeded)):
        return False
    if isinstance(error, ProviderError):
        return True  # unreachable, timed out, or an error reply from the model
    return isinstance(error, OSError) and not isinstance(error, FileNotFoundError)


def _is_due(now: datetime | None = None):
    now = now or _now()
    return or_(
        OnboardingJob.next_attempt_at.is_(None), OnboardingJob.next_attempt_at <= now
    )


def _document_ids(job: OnboardingJob) -> tuple[uuid.UUID, uuid.UUID]:
    return job.transcript_document_id, job.intake_document_id


def _job_sources(db: Session, job: OnboardingJob) -> list[SourceInput]:
    """The job's transcript and intake text, and nothing else the client has.

    Both must have text; a draft from only one of them would be incomplete.
    """
    rows = db.execute(
        select(SourceDocument, ExtractedText)
        .join(ExtractedText, ExtractedText.document_id == SourceDocument.id)
        .where(
            SourceDocument.id.in_(_document_ids(job)),
            SourceDocument.client_id == job.client_id,
        )
    ).all()
    texts = {document.id: (document, extracted.text) for document, extracted in rows}
    sources = []
    for document_id, kind in (
        (job.transcript_document_id, DocumentKind.TRANSCRIPT),
        (job.intake_document_id, DocumentKind.INTAKE),
    ):
        document, text = texts.get(document_id, (None, ""))
        if document is None or document.kind != kind or not text.strip():
            raise ValueError(f"The {kind.value} has no extracted text")
        sources.append(
            SourceInput(document_id=str(document_id), kind=kind.value, text=text)
        )
    return sources


def _profile_for(db: Session, client_id: uuid.UUID) -> ClientProfile:
    """The client's newest profile, created if the client has none yet."""
    profile = db.scalar(
        select(ClientProfile)
        .where(ClientProfile.client_id == client_id)
        .order_by(ClientProfile.created_at.desc(), ClientProfile.id.desc())
        .limit(1)
    )
    if profile is None:
        profile = ClientProfile(client_id=client_id)
        db.add(profile)
        db.flush()
    return profile


class RecordingProvider:
    """Passes each call to the real provider and keeps the replies (#161).

    Only the replies' metadata is saved (model, tokens, time), never their text.
    """

    def __init__(self, inner: ModelProvider):
        self.inner = inner
        self.responses: list[ModelResponse] = []

    def generate(self, prompt: str, **kwargs) -> ModelResponse:
        try:
            response = self.inner.generate(prompt, **kwargs)
        except ProviderError as error:
            # A cut-off or blocked reply can't be used, but its tokens were spent (#222).
            if error.response is not None:
                self.responses.append(error.response)
            raise
        self.responses.append(response)
        return response


def run_fields(model: RecordingProvider | None) -> dict:
    """Job columns describing one attempt's model calls (#161).

    Empty values when the model never answered, e.g. a missing setting or a
    document that couldn't be read. Token totals are null if any reply had no
    count, so a partial total is never shown as the real one.
    """
    responses = model.responses if model is not None else []
    if not responses:
        return {
            "model_provider": None,
            "model_name": None,
            "prompt_version": None,
            "model_calls": 0,
            "prompt_tokens": None,
            "output_tokens": None,
            "model_duration_ms": None,
        }
    return {
        "model_provider": responses[-1].provider,
        "model_name": responses[-1].model,
        "prompt_version": prompt_version(),
        "model_calls": len(responses),
        "prompt_tokens": _total(response.prompt_tokens for response in responses),
        "output_tokens": _total(response.output_tokens for response in responses),
        "model_duration_ms": sum(response.duration_ms for response in responses),
    }


def _add_run(
    db: Session,
    job_id: uuid.UUID,
    attempt: int,
    recorder: RecordingProvider | None,
    outcome: str,
) -> None:
    """Add this attempt's run record to the session, if the model was called."""
    fields = run_fields(recorder)
    if not fields["model_calls"]:
        return  # nothing was spent
    db.add(
        OnboardingJobRun(
            job_id=job_id,
            attempt=attempt,
            outcome=outcome,
            finished_at=_now(),
            cost_usd=run_cost(fields["prompt_tokens"], fields["output_tokens"]),
            **fields,
        )
    )


def _save_run(db, job_id, attempt, recorder, outcome) -> None:
    """_add_run after a rollback; logs instead of failing if the database is down."""
    try:
        _add_run(db, job_id, attempt, recorder, outcome)
        db.flush()
    except Exception:
        db.rollback()
        log.exception("Could not save the run record of onboarding job %s", job_id)


def run_cost(prompt_tokens: int | None, output_tokens: int | None) -> float | None:
    """Estimated cost in USD from the AI_PRICE_* settings; None if tokens are unknown."""
    if prompt_tokens is None or output_tokens is None:
        return None
    return (
        prompt_tokens * settings.AI_PRICE_INPUT_PER_MTOK_USD
        + output_tokens * settings.AI_PRICE_OUTPUT_PER_MTOK_USD
    ) / 1_000_000


def check_monthly_limits(db: Session, now: datetime | None = None) -> None:
    """Raise UsageLimitExceeded once this month's tokens or budget are used up.

    Months are calendar months in UTC, counted from the run records (#222).
    Runs whose provider didn't report tokens count as 0, so set the limits
    with some room.
    """
    max_tokens = settings.AI_MONTHLY_MAX_TOKENS
    budget = settings.AI_MONTHLY_BUDGET_USD
    if not max_tokens and not budget:
        return
    start = (now or _now()).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_month = (start + timedelta(days=32)).replace(day=1)
    tokens, cost = db.execute(
        select(
            func.coalesce(
                func.sum(
                    func.coalesce(OnboardingJobRun.prompt_tokens, 0)
                    + func.coalesce(OnboardingJobRun.output_tokens, 0)
                ),
                0,
            ),
            func.coalesce(func.sum(OnboardingJobRun.cost_usd), 0),
        ).where(OnboardingJobRun.finished_at >= start)
    ).one()
    again = f"New drafts can start again on {next_month:%B} 1"
    if max_tokens and tokens >= max_tokens:
        raise UsageLimitExceeded(
            f"This month's AI token limit is used up ({int(tokens):,} of "
            f"{max_tokens:,} tokens since {start:%B} 1). {again}, "
            "or an admin can raise AI_MONTHLY_MAX_TOKENS."
        )
    if budget and float(cost) >= budget:
        raise UsageLimitExceeded(
            f"This month's AI budget is used up ({_dollars(float(cost))} of "
            f"{_dollars(budget)} since {start:%B} 1). {again}, "
            "or an admin can raise AI_MONTHLY_BUDGET_USD."
        )


def _dollars(amount: float) -> str:
    """$12.50, or $0.0027 below a dollar, where a draft costs a fraction of a cent."""
    return f"${amount:,.2f}" if amount >= 1 else f"${amount:.4f}"


def _total(counts) -> int | None:
    counts = list(counts)
    return None if any(count is None for count in counts) else sum(counts)


def _describe(error: Exception) -> str:
    """A short reason safe to show in the app (no model output or file paths)."""
    if isinstance(error, ProviderConfigError):
        return f"AI provider is not configured: {error}"
    if isinstance(error, UsageLimitExceeded):
        return str(error)  # written for staff: which limit, and how to get past it
    if isinstance(error, ProviderError):
        return f"AI provider failed: {type(error).__name__}"
    if isinstance(error, ValidationError):
        return "Agent reply did not match the client profile format"
    if isinstance(error, UnsupportedDocumentTypeError):
        return str(error)
    if isinstance(error, FileNotFoundError):
        return "Stored document file is unavailable"
    if isinstance(error, OSError):
        return "Document storage is unavailable"
    if isinstance(error, (ValueError, LookupError)):
        return f"Draft could not be saved: {error}"
    return "Unexpected error; see server logs"


def _now() -> datetime:
    return datetime.now(UTC)
