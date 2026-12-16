# Operon Backend

FastAPI service backed by PostgreSQL (SQLAlchemy 2 + psycopg 3).

## Running locally

```bash
cp .env.example .env     # then set POSTGRES_PASSWORD (required)
docker compose up --build api db
```

The API is served on port 8000 (docs at `/api/v1/docs`). Postgres runs in the
`db` service (database `operon`, user `operon`, password from `POSTGRES_PASSWORD`).

## Model choice (#155)

The team model is **`qwen2.5:14b`** (Ollama, Q4_K_M, about 9 GB). Pull it with
`ollama pull qwen2.5:14b`; `.env.example` already sets `OLLAMA_MODEL` to it.

**Why:** it is the most accurate model we tried. The smaller ones miss real
conflicts or fail most drafts. It isn't perfect: 7 of the 9 regression cases
pass on a CPU-only laptop (8 of 9 in the Nov 2 run). Bigger models (e.g. 32B,
about 20 GB) don't fit the team's laptops. We tried the candidates smallest
first, on the current generation path
(source-linked prompt, schema-constrained output, one repair attempt, quote
matching from #156), at temperature 0 and seed 42:

| Model | 9 regression cases | Both pairs ×3 through the app |
| --- | --- | --- |
| `llama3.2:3b` (2 GB) | 0/9 drafts passed (#155 comment) | not run |
| `qwen2.5:7b` (4.7 GB) | 5/9: missed the email conflict twice; 2 timed out at 120 s | not run |
| `qwen2.5:14b` (9 GB) | 7/9: `phone_conflict_prose` failed validation after the repair attempt, plus the known 9th case | 6/6: both pairs 3/3, each on the first attempt (3 to 9.5 min per job, CPU only) |

- The regression cases are `tests/fixtures/onboarding_flags/` (5 + 4), run with
  `scripts/evaluate_profile_flags.py`. The pairs are `tests/fixtures/baseline/`
  `transcript_N` + `intake_N`, each uploaded 3 times through the app.
- `qwen2.5:7b` failed on accuracy, not just speed: it didn't notice that the
  transcript and intake give different emails.
- `qwen2.5:14b` passed `phone_conflict_prose` on Nov 2 (8/9) but failed it on
  Nov 11, with the same model build (`7cdf5a0187d5`), prompt and schema. Only
  the machine (CPU only) and the Ollama version (0.40.13 → 0.40.16) differed,
  so temperature 0 and a fixed seed don't guarantee the same answer on
  different hardware. A reply that fails validation is never saved as a
  draft; the job fails with a reason instead.
- The 9th case (`phone_conflict_without_business_number`) is a **known failure**
  for every model (see `docs/evaluation/us-3.3-status.md`): the model reports
  `email` and `business_address` missing although the intake states both. It
  stays in the set so the gap stays visible.
- Raw results: `docs/evaluation/m2-qwen2.5-7b.json`, `m2-qwen2.5-14b.json`,
  `m2-qwen2.5-14b-rerun.json` (the two cases that first timed out, rerun with a
  30-minute timeout) and `m2-qwen2.5-14b-pairs.tsv` (the app runs).

**Hardware needed:**

| Setup | Time per draft | What to set |
| --- | --- | --- |
| The machine used for the US 3.3 evaluation (Nov 2) | 17 to 63 s | defaults (`OLLAMA_TIMEOUT_SECONDS=120`, `JOB_TIMEOUT_SECONDS=600`) |
| CPU only, 16 GB RAM (Ryzen AI 5 340, integrated GPU; tested Nov 11) | 3.5 to 15 min per model call | `OLLAMA_TIMEOUT_SECONDS=1800`, `JOB_TIMEOUT_SECONDS=3600` |

- The model needs about 9 GB of free memory on top of Docker; close other apps
  on a 16 GB machine.
- On CPU only, every model call takes longer than the default 120 s, and a job
  (up to 2 calls) can take longer than the default 10-minute job limit, so
  raise both. Compose now passes `OLLAMA_TIMEOUT_SECONDS` and
  `JOB_TIMEOUT_SECONDS` from `.env` to the API.
- For the demo, run Ollama on a machine with a dedicated GPU (or Apple
  Silicon), so a draft finishes in about a minute.
- Ollama's default context (4096 tokens) is enough: a prompt is about 1,000
  tokens, about 2,000 with the repair attempt.

## Managed model for the hosting spike (#221)

`AI_PROVIDER=gemini` sends model calls to Google's Gemini API instead of Ollama,
through the same redaction (#170) and run records (#161). It needs
`GEMINI_API_KEY` and `GEMINI_MODEL` (and optionally `GEMINI_TIMEOUT_SECONDS`,
default 120). It exists to compare hosting options; the results and the open
decision for FA Systems are in `docs/evaluation/hosting-spike-221.md`.

- The key is sent in a request header only and never logged.
- The free tier may let Google use requests to improve its products, so use it
  with synthetic test data only, never real client documents.
- The `/status` page still checks Ollama only.

## Dependencies (hashed lock files)

`requirements.txt` (app) and `requirements-dev.txt` (tests) list the direct
dependencies. Installs use generated lock files that pin every package,
including transitive ones, with SHA-256 hashes:

- `requirements.lock`: installed by the Docker image.
- `requirements-dev.lock`: app + test dependencies, installed by CI.

Don't edit the `.lock` files by hand. **Rerun both commands whenever
`requirements.txt` or `requirements-dev.txt` changes**, and commit the updated
lock files with that change. Run them from the repo root (not `backend/`) with
[uv](https://docs.astral.sh/uv/):

```bash
uv pip compile backend/requirements.txt \
  --universal --python-version 3.13 --generate-hashes \
  --exclude-newer "14 days" --exclude-newer-package pypdf=false \
  -o backend/requirements.lock

uv pip compile backend/requirements.txt backend/requirements-dev.txt \
  --universal --python-version 3.13 --generate-hashes \
  --exclude-newer "14 days" --exclude-newer-package pypdf=false \
  -o backend/requirements-dev.lock
```

The locks target Python 3.13. `--universal` makes them work on both Linux x86
(CI) and ARM (Docker on Macs). `--exclude-newer "14 days"` keeps transitive
dependencies on releases at least two weeks old. `--exclude-newer-package`
exempts `pypdf` because its pin in `requirements.txt` is newer than that. Remove
the exemption once that pin is two weeks old.

To run the tests locally, install the dev lock into a virtualenv:

```bash
pip install --require-hashes --only-binary=:all: -r backend/requirements-dev.lock
```

## Logging

Set `LOG_LEVEL` to `DEBUG`, `INFO` (default), `WARNING`, `ERROR` or `CRITICAL`
(in `.env` for compose; `compose.prod.yaml` uses `WARNING`). An unknown value
stops the app at startup. It sets the level for the app's own loggers; uvicorn's
request and startup lines follow its own `--log-level`.

| Level | What you see |
|---|---|
| `DEBUG` | Everything below, plus each model call's duration and prompt/reply sizes, and skipped job claims. |
| `INFO` | Uploads, extractions and job attempts starting and succeeding (IDs, sizes, durations). |
| `WARNING` | Retries scheduled, jobs recovered after a crash, lost claims. |
| `ERROR` | Jobs that failed for good, and failures with their tracebacks. |

**Logs never contain document text.** Log IDs, kinds, counts, sizes, durations
and error types; never uploaded or extracted text, filenames, prompts, model
replies or profile values. Use `logging.getLogger(__name__)` and pass values as
`%s` arguments.

Exception messages are the risk you can't see at the call site (a pydantic
`ValidationError` quotes the model reply; SQLAlchemy errors quote SQL values),
so `src/logging_config.py` prints tracebacks with every frame and exception
type, but withholds the message unless the type is listed in
`SAFE_MESSAGE_TYPES` (our provider and document errors, whose messages we write).
Add a type there only if its message can never contain document data.
`tests/test_logging.py` runs failing jobs with marker text and checks it never
reaches the logs.

## Database schema (no migrations yet)

Tables are created when the app starts, using `Base.metadata.create_all()` in
`src/main.py`. This only creates tables that don't exist yet. It never changes
existing ones.

Adding a new table only requires rebuilding and restarting the backend. Startup
creates missing tables without changing existing ones or deleting uploaded files.

After changing columns or constraints on an existing table in `src/models.py`,
reset your local development database:

```bash
docker compose down -v   # -v deletes the db_data and document_storage volumes
docker compose up --build api db
```

Alembic was removed on purpose for now. It should come back before we have any
data we can't wipe (shared staging, prod, or real client data).

## Production database roles (#214)

In production nobody, including the app, uses the Postgres superuser day to day.
`src/db_roles.py` sets up three roles:

| Role | Used by | Can |
|---|---|---|
| `operon_migrator` | Whoever applies `migrations/*.sql` | Create, alter and drop tables (owns them) |
| `operon_app` | The backend (`DATABASE_URL`) | Read, insert, update and delete rows only |
| `operon_support` | A named person investigating a problem | Read only, except stored credentials |

`compose.prod.yaml` connects the backend as `operon_app` and sets
`AUTO_CREATE_TABLES=false`, because that role can't create the tables at startup.
`src/create_schema.py` creates them instead, as `operon_migrator`.

### First production setup

Put the passwords in the server's `.env` (see `.env.example`), each one different,
then:

```bash
# 1. Start only the database.
docker compose -f compose.prod.yaml up -d postgres

# 2. Create the roles, as the superuser. Rerun whenever a password changes.
export ADMIN_DATABASE_URL='postgresql://operon_user:<superuser password>@postgres:5432/operon_prod'
docker compose -f compose.prod.yaml run --rm \
  -e ADMIN_DATABASE_URL -e OPERON_MIGRATOR_PASSWORD \
  -e OPERON_APP_PASSWORD -e OPERON_SUPPORT_PASSWORD \
  backend python -m src.db_roles

# 3. Create the tables, as the migrator.
export MIGRATOR_DATABASE_URL='postgresql://operon_migrator:<migrator password>@postgres:5432/operon_prod'
docker compose -f compose.prod.yaml run --rm -e MIGRATOR_DATABASE_URL \
  backend python -m src.create_schema

# 4. Start everything.
docker compose -f compose.prod.yaml up -d
```

Both scripts are safe to rerun. On a database that already has tables (made by the
superuser before #214), step 2 moves them to `operon_migrator`, and step 3 does
nothing.

### Changing the schema later

- **New table:** deploy the new code, then rerun step 3.
- **Changed columns:** apply the SQL file as `operon_migrator`, not the superuser,
  so the other two roles get access to anything it creates:

  ```bash
  docker compose -f compose.prod.yaml exec -T postgres \
    psql -v ON_ERROR_STOP=1 -U operon_migrator -d operon_prod < backend/migrations/<file>.sql
  ```

If the superuser creates a table by mistake, rerun step 2.

`operon_support` can't read stored credentials: `users.password_hash`,
`sessions.token_hash`, `sessions.csrf_token_hash` and `invitations.token_hash`
(`SECRET_COLUMNS` in `src/db_roles.py`). The app still can, to sign people in.
Because of this, `SELECT *` on those three tables is refused for support: list the
columns instead. A column added to them later stays hidden from support until
step 2 or 3 is rerun.

Note that inside the `postgres` container, `psql` doesn't ask for a password, so
anyone who can run `docker` on the production server can connect as any role,
including the superuser. Shell access to that server must be limited to the same
named people. Who holds each password and server login is in the access policy on
the wiki.

## Document kind and client list (#35)

Uploads accept an optional `kind` form field, `transcript` or `intake`, so the
agent and reviewers can tell a sales transcript from intake answers. It is
returned on every document response and is `null` for documents uploaded
without one. Any other value returns `422` and nothing is saved.

`GET /api/v1/clients` lists every client sorted by name, for the upload screen's
client picker. The client endpoints moved from `/clients` to `/api/v1/clients`,
matching the documents endpoints, so the frontend proxy and Caddy forward them.

Fresh databases get the `kind` column through `create_all`. An existing
development database needs this additive script, which can be rerun and leaves
existing documents unchanged with `kind = NULL`:

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backend/migrations/003_add_document_kind.sql
```

## Extracted document text

The `extracted_texts` table stores derived plain text separately from the original
uploaded file. Its primary key, `document_id`, also references `source_documents`,
so each document has at most one extracted-text record. The record contains a
PostgreSQL `TEXT` value and a database-generated, timezone-aware `extracted_at`.

A document can exist before extraction. Deleting its extracted-text record keeps
the source document; deleting the source document removes its derived text.

## Document extraction API

Uploads are validated before any file or metadata is saved: unsupported formats
return `415`, and corrupt or unreadable content returns `422`. Empty files still
return `400`, and oversized files return `413`. Validation reuses the extractors
but does not save extracted text; request extraction separately to persist it.
Previously stored files retain extraction-time error handling.

Upload the original file first, then request extraction separately. TXT, Markdown
(`.md`/`.markdown`), and unencrypted text-based PDF are supported. OCR and audio
transcription are outside this feature. TXT and Markdown support UTF-8 and
BOM-marked UTF-16.

PDFs are limited to 100 pages, including blank and image-only pages. Larger PDFs
return `422` before any text is extracted, during both upload validation and
extraction of previously stored files.

| Request | Behavior |
| --- | --- |
| `POST /api/v1/clients/{client_id}/documents` | Saves the original file and returns its metadata (`201`). |
| `POST /api/v1/clients/{client_id}/documents/{document_id}/extract` | Extracts and saves text, or returns the existing result (`200`). No request body is needed. |
| `GET /api/v1/clients/{client_id}/documents/{document_id}/text` | Returns saved text (`200`); does not perform extraction. |

The extraction and text responses contain `document_id`, `text`, and
`extracted_at`. Repeated extraction keeps the saved result and timestamp. The
original upload and metadata stay unchanged. A filename's extension selects the
extractor; files without extensions use their recorded MIME type.

After an extractor fix, use
`POST /api/v1/clients/{client_id}/documents/{document_id}/extract?force=true`
to re-extract the original with the current extractor. This replaces the saved
text and refreshes `extracted_at`, even if the text is unchanged. The document
lock still serializes extraction requests. If re-extraction fails, the previous
text and timestamp remain available. Normal requests continue to reuse saved
text; extractor updates do not automatically refresh existing results. The
100-page PDF limit also applies to forced extraction.

Both text endpoints return `404` for another client's document or an unknown ID.
Text retrieval also returns `404` before successful extraction. Extraction returns
`415` for unsupported formats, `422` for invalid or unreadable content (including
encrypted/no-text PDFs), `409` if the original file is missing, and `503` for other
storage access failures.

### Try the complete flow

Rebuild the backend so it loads the new routes and creates any missing tables:

```bash
docker compose up --build -d api db
```

For a local demonstration, create a synthetic client:

```bash
docker compose exec -T db psql -U operon -d operon \
  -c "INSERT INTO clients (id, name) VALUES \
  ('11111111-1111-1111-1111-111111111111', 'Demo Client') \
  ON CONFLICT (id) DO NOTHING;"
```

Upload a sample Markdown transcript:

```bash
printf '%s\n' '# Client meeting' '' '**Alice:** Hello.' > /tmp/operon-transcript.md
curl -X POST http://localhost:8000/api/v1/clients/11111111-1111-1111-1111-111111111111/documents \
  -F 'file=@/tmp/operon-transcript.md;type=text/markdown'
```

Copy the returned `id` and replace `DOCUMENT_ID` in both requests:

```bash
curl -X POST http://localhost:8000/api/v1/clients/11111111-1111-1111-1111-111111111111/documents/DOCUMENT_ID/extract
curl http://localhost:8000/api/v1/clients/11111111-1111-1111-1111-111111111111/documents/DOCUMENT_ID/text
```

Both responses should contain `Client meeting\n\nAlice: Hello.` as their `text`.
The same routes are available interactively at `http://localhost:8000/api/v1/docs`.

## Latest approved profile and playbook versions (#19)

This backend feature builds on `feature/18-version-logic` plus current `main`.
Each version has a nullable, timezone-aware `approved_at` timestamp. `NULL` means
unapproved. Creation and editing always produce unapproved versions; approval is
not inherited from the previous snapshot. Approval metadata is separate from the
immutable snapshot data.

| Request | Result |
| --- | --- |
| `GET /api/v1/client-profiles/{profile_id}/latest-approved` | Highest numbered approved version of this profile. |
| `GET /api/v1/playbooks/{playbook_id}/latest-approved` | Highest numbered approved version of this playbook. |

Both endpoints return `200` with the version ID, parent ID, `version_number`,
`data`, `created_at`, and `approved_at`. Ordering uses **version number**, not
approval time: approving version 2 after version 3 still returns version 3.
A newer draft is excluded. UUID remains a deterministic final tie-breaker in
the query, but the current schema rejects duplicate version numbers per parent.

An existing record with no approved versions returns `404` with
`{"detail": "No approved version found"}`. An unknown parent returns `404` with
`Client profile not found` or `Playbook not found`. Invalid UUIDs return `422`.
The service functions in `src/versioning.py` return `None` when no approved
version matches, including for an unknown parent.

#19 introduced retrieval only. The #20 branch now adds approval endpoints that
set `approved_at` and mark dependent artifacts stale in the same transaction.
Sending an `approved_at` key in an update endpoint's JSON data does not approve a
version. No frontend approval controls are included. The current approval endpoints
accept `approved_by` in the request; authenticated reviewer authorization and
audit tracking remain separate work.

### Existing development databases

Fresh databases get the new columns through `create_all`. If you already ran
#18's version tables, apply this additive script before starting the updated API:

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backend/migrations/001_add_version_approved_at.sql
```

The script can be rerun. It preserves existing data and leaves all existing
versions unapproved. Do not infer approval from their age or version number.

### Tests

With the backend and test requirements installed and `TEST_DATABASE_URL` pointing
to a dedicated database whose name ends in `_test`:

```bash
pytest tests/test_latest_approved.py -q
```

The existing CI `pytest --cov` command includes these tests automatically. Tests
use PostgreSQL and create approval timestamps directly; they do not require an
approval UI, Ollama, or a running frontend.

## Upgrade existing version tables for staleness (#20/#21)

The staleness branch adds `status` and `approved_by` to profile/playbook versions,
plus unique `(parent_id, version_number)` constraints. `create_all` does not alter
existing tables. To preserve an existing #18/#19 development database, stop the API
and apply the additive upgrade before starting the new code:

```bash
docker compose stop api
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backend/migrations/002_version_review_and_uniqueness.sql
docker compose up --build -d api
```

Run this only when both profile/playbook version tables already exist. Fresh
databases receive the current schema at startup, including new artifact tables.
The script adds `approved_at` too if the earlier upgrade was not applied.

When adding `status`, only existing non-null approval timestamps are mapped to
`approved`; other records become `draft`. Unknown historical reviewers stay NULL.
Rerunning the script preserves existing statuses and approval metadata. It adds
constraints for **both** profile and playbook version numbers. If duplicates exist,
the whole transaction aborts without deleting or renumbering any history. Inspect
and resolve those records explicitly before rerunning; do not discard history to
make the constraint pass.

Tests for preservation, reruns, and rollback on duplicates are in
`tests/test_version_review_migration.py`. #21's requirement-to-test mapping and
CI command are in `tests/README.md`.


## Source-linked draft profiles (#40)

`POST /api/v1/client-profiles/{profile_id}/source-drafts` accepts the #39 output:
`name`, `needs`, `goals`, and `source_references` (each with `field`,
`document_id`, and `quote`). Create the profile first using the existing endpoint.
Documents must belong to that profile's client and have saved extracted text.
Missing profiles return 404; invalid or incomplete evidence returns 422 without
saving a version. Document IDs must be stored UUIDs. Quote matching verifies
provenance, not whether the model's interpretation is correct.

A successful request returns 201 with a new draft version. Profile values and
references are stored together in the existing immutable `data` JSON snapshot;
no migration is required, and old versions remain unchanged. Retrieve evidence
through `GET /api/v1/client-profiles/{profile_id}/versions` in each version's `data`.
The existing latest-approved endpoint continues to return only approved versions.
Like the other API routes, it lives under `/api/v1`, so the frontend reaches
it through the Vite dev proxy. Existing generic profile endpoints keep their current behavior.

## Onboarding draft job (#36)

Uploading a document only saves it. The onboarding agent needs both of a
client's sources, so a draft starts in a separate call once the transcript and
the intake answers are uploaded (the upload page makes it from `onUploaded`):

`POST /api/v1/clients/{client_id}/onboarding-jobs`

```json
{"transcript_document_id": "<uuid>", "intake_document_id": "<uuid>"}
```

Both documents must belong to the client (404 otherwise) and have the matching
`kind`, `transcript` and `intake` (422 otherwise). The call saves a `pending`
job pinned to those two documents and returns `201`. After the response is
sent, a FastAPI background task:

1. extracts both documents' text, reusing text that was already extracted,
2. sends exactly those two documents to the source-linked profile prompt (#39);
   other documents the client has are never included,
3. saves the validated result as a new draft version of the client's newest
   profile, creating a profile if the client has none (#40).

There is one job per transcript/intake pair. Calling again with the same pair
returns the existing job with `200` and starts nothing new; if that job had
failed, it is queued again. A new pair (for example a corrected transcript)
gets its own job.

The status moves `pending` → `running` → `succeeded` or `failed`, and each step
is committed so it can be watched while the model runs. Check it with
`GET /api/v1/clients/{client_id}/onboarding-jobs/{job_id}`: `status`, a short
`error` on failure, `result_version_id` on success, and timestamps. Another
client's job returns 404.

Failures are recorded on the job and never undo the uploads or their extracted
text. Model errors, unsupported evidence, malformed replies, or a document
without text save no profile version. The full traceback goes to the server
log; `error` stays short and does not include model output.

A job runs only when it is `pending`, so running the same job twice does
nothing. Crash recovery and retries are covered in the next section (#37).

New databases get the table from `create_all`. For an existing database, apply
`backend/migrations/004_add_onboarding_jobs.sql`.

## Job recovery and retries (#37)

The pending job is committed before anything runs, so a crash or restart can't
lose it. A single worker thread, started with the API, then:

- runs due `pending` jobs one at a time, oldest first, including jobs whose
  start call's background task never ran;
- every `JOB_POLL_SECONDS`, puts `running` jobs whose lease has expired back to
  `pending`, or marks them `failed` once they have no attempts left.

Claiming is recovery-safe. A runner claims a job with a conditional update that
counts the attempt (`attempts`) and starts a lease of `JOB_TIMEOUT_SECONDS`.
The worker skips rows another runner has locked (`SKIP LOCKED`). A run can only
finish the attempt it claimed, in the same transaction that saves the draft, so
a run that outlived its lease can't save a second draft.

Temporary failures (model unreachable, timed out or answering with an error,
storage unavailable) go back to `pending` with `error` and `next_attempt_at`
set, waiting `JOB_RETRY_DELAY_SECONDS` times the attempt number. Bad model
output, unsupported evidence, a missing file or a missing model setting fail
straight away, because retrying wouldn't help.

| Setting | Default | Meaning |
| --- | --- | --- |
| `BACKGROUND_WORKER_ENABLED` | `true` | Start the worker with the API. |
| `JOB_POLL_SECONDS` | `5` | Wait between worker rounds. |
| `JOB_TIMEOUT_SECONDS` | `600` | Lease length; a longer run counts as abandoned. Keep it above `OLLAMA_TIMEOUT_SECONDS`. |
| `JOB_RETRY_ATTEMPTS` | `3` | Retries after the first attempt. |
| `JOB_RETRY_DELAY_SECONDS` | `30` | Base wait before a retry. |

The worker assumes one API process. `MAX_CONCURRENT_JOBS` in
`compose.prod.yaml` is not used yet. After a crash, a job that was running is
retried once its lease expires, so up to `JOB_TIMEOUT_SECONDS` later.
The status endpoint also returns `attempts` and `next_attempt_at`. Starting a
failed pair again resets its attempts.

For an existing database, apply `backend/migrations/005_add_onboarding_job_retries.sql`
after 004.

## Run details: model, prompt version, tokens and time (#161)

Every onboarding job records what its latest attempt sent to the model, whether
the attempt succeeded or failed. The status endpoint returns these fields:

| Field | Meaning |
| --- | --- |
| `model_provider`, `model_name` | Which provider and model answered (e.g. `ollama`, `qwen2.5:7b`). |
| `prompt_version` | `source-profile-` plus a 12-character hash of the prompt instructions, the repair instructions and the response schema. It changes whenever any of them changes, and never depends on the client's documents. |
| `model_calls` | `1`, or `2` when the repair attempt ran. `0` if the model never answered (for example a missing model setting or an unreadable document). |
| `prompt_tokens`, `output_tokens` | Totals over those calls, as reported by Ollama (`prompt_eval_count`, `eval_count`). `null` if a reply didn't include a count. |
| `model_duration_ms` | Total time spent waiting for the model. The whole job's time is `finished_at - started_at`. |

Each new attempt starts with empty values, and starting a failed pair again
clears them. Only this metadata is saved, never the prompt or the reply text.

For an existing database, apply `backend/migrations/013_add_onboarding_job_run_fields.sql`
after 012:

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backend/migrations/013_add_onboarding_job_run_fields.sql
```

## Token and cost limits (#222)

Limits that stop a bug or misuse from running up a bill. All come from
settings (`.env`, passed through `compose.yaml`); `0` turns a limit off.

| Setting | Default | What it stops |
| --- | --- | --- |
| `AI_MAX_OUTPUT_TOKENS` | 8000 | One model reply that keeps generating. Sent to the model (Ollama `num_predict`, Gemini `maxOutputTokens`); a reply cut off by it fails the run. |
| `AI_RUN_MAX_TOKENS` | 20000 | One draft (both model calls together) going over this many tokens. Checked after every call, and before each one using an estimate of the prompt (5 characters per token), so an oversized document is never sent. |
| `AI_MONTHLY_MAX_TOKENS` | 0 (off) | New drafts once this month's runs have used this many tokens. |
| `AI_MONTHLY_BUDGET_USD` | 0 (off) | New drafts once this month's estimated cost reaches this amount. Needs both prices below; the API refuses to start without them. |
| `AI_PRICE_INPUT_PER_MTOK_USD`, `AI_PRICE_OUTPUT_PER_MTOK_USD` | 0 | The model's price per million tokens, used to estimate each run's cost. |

A draft normally uses about 2,000 to 7,000 tokens, so the per-reply and
per-draft defaults only stop runaways. The monthly limits are off by default
because a local model costs nothing per token; set them before using a paid
model.

**When a limit is hit**, the job fails right away with a reason staff see on
the draft progress page (which limit, and the setting an admin can raise). It is
not retried, and no draft is saved.

**Run records.** Every attempt that called the model adds a row to
`onboarding_job_runs` (tokens, calls, time, model, prompt version and estimated
cost), whether it succeeded, failed or will be retried. The job row only keeps
its latest attempt (#161), so the monthly limits add up these rows instead.
Months are calendar months in UTC.

**Limits of the limits:**
- A reply without token counts can't be counted (it is logged). Ollama and
  Gemini both report counts, and replies that can't be used (cut off, blocked or
  empty) are counted too.
- A call that times out or fails with an error reports no tokens, so it isn't
  counted.
- The monthly check runs before each draft, so one draft can go past the
  monthly limit by up to about `AI_RUN_MAX_TOKENS` plus its last reply.
- An attempt that crashes mid-call (server restart) leaves no run record.

For an existing database, apply `backend/migrations/015_add_onboarding_job_runs.sql`
after 014. It also copies the latest attempt of each existing job into the new
table, so this month's earlier drafts count.

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < backend/migrations/015_add_onboarding_job_runs.sql
```


## Missing onboarding information and potential conflicts (#43)

Source-linked drafts now extract these nullable, source-backed text fields:
`business_number`, `website`, `domain_platform`, `meta_business_manager`,
`facebook_page`, `instagram`, `phone_number`, `email`, and `business_address`.
The client name and these nine fields are mandatory for completeness checks.
Needs and goals are optional. No restrictive business-number,
URL, or domain-platform format rules are assumed. Account values are IDs, URLs, or
handles, never passwords. Either source may supply a field.

The generation prompt uses a compact JSON output contract, compares both sources
before selecting values, and keeps list values separate from their evidence.
The provider receives the Pydantic JSON schema to constrain decoding, including
this job's document IDs. Strict validation still applies to every response.
Ordinary text/JSON provider calls retain their existing behavior.

During generation only, missing scalar references may be completed from exact
literal value occurrences in the supplied sources. An added terminal period/question/exclamation mark may be removed only when
the remaining quote occurs exactly in the same document. Unsupported text and
changes inside a quote are never matched approximately. References redundantly repeated for a null
conflicted scalar are removed only when they exactly duplicate already validated
conflict alternatives; both claims remain preserved there. Paraphrased values
still require model-supplied evidence. The direct source-draft API remains strict
and does not apply this generation normalization.

The selected client name stays outside the model prompt. When the documents
identify different clients, the generated draft keeps the validated name
alternatives and leaves name, needs and goals unset or empty. The review page
also prompts the reviewer to check a populated name that differs from the
selected client, even when the two documents agree.

The generation prompt proposes `conflicts`, each with `field`, `explanation`, and
exactly two `alternatives` containing `value`, `document_id`, and an exact `quote`.
One alternative must cite a stored transcript and the other a stored intake for
this client. Both claims concern the same fact/context; complementary information
and formatting differences are not inherently conflicts. Scalar fields with a
conflict stay null, with both alternatives available for review. Group-level
`needs`/`goals` conflicts and existing item paths are also supported. Evidence
validates provenance, not the model's semantic interpretation.

The server recomputes `assessment: {rules_version: 1, missing_fields: [...]}`
during generation and source-draft saving. A mandatory field is missing when it
has neither a supported scalar value nor a validated conflict. Incoming assessment
claims cannot suppress missing fields. Unknown paths, duplicate conflicts, blank
values, invented quotes, wrong kinds or another client's evidence are rejected.
A failed save produces no new version; job validation failures follow existing
failure handling. Old ordinary source references can still use untyped documents,
but conflict evidence requires stored kinds.

Everything is saved in the existing immutable version JSON; no migration is
needed. Historical versions without assessment stay unassessed. The generic
profile update endpoint remains an unvalidated JSON editing endpoint and does not
recompute completeness or establish conflict-resolution/approval guarantees.
The review edit endpoint (#60) preserves untouched assessment entries (see below).
The source-draft endpoint validates the supplied evidence; it does not scan
all documents a client owns. The onboarding job compares its exact pinned pair.

Resolution and approval blocking are follow-up review-flow work, as described in
the architecture; this change does not implement those controls. The agent makes at most one additional model call when structured output or
evidence validation fails, following the architecture's bounded repair rule.
The original documents, failed reply and validation error are supplied as data;
the repaired response must pass the same full validator. A second invalid reply
fails the job with no draft saved. Provider failures still use the existing job
retry policy; they do not trigger this validation repair.


## Review inbox (#54)

`GET /api/v1/reviews` lists the profile drafts waiting for a reviewer, newest
first (by `created_at`, then `version_id`). No drafts returns `200` with `[]`.

```json
[
  {
    "version_id": "<uuid>",
    "client_profile_id": "<uuid>",
    "version_number": 2,
    "client_id": "<uuid>",
    "client_name": "Maya's Bakery",
    "created_at": "2026-11-09T14:03:12.511Z",
    "status": "draft"
  }
]
```

A version is listed when all of these hold:

- it is the highest `version_number` of its profile; an older draft with a
  newer version (approved or not) is superseded and not listed,
- its status is `draft` or `in_review` (nothing sets `in_review` yet),
- its `data` is not empty. This leaves out the `{}` version 1 that
  `POST /client-profiles` creates. Drafts from the onboarding job, the
  source-draft endpoint and `PUT` corrections always have data, so a correction
  to a generated draft replaces it in the inbox.

There is one item per profile, not per client: a client with two profiles that
both have a pending draft appears twice. `created_at` is when that version was
saved, which for a generated draft is when it was generated. `version_id` and
`client_profile_id` are what the draft detail view (#57) needs to open it.

The list is not paginated; it only holds unreviewed drafts. If it grows,
cursor paging on `(created_at, version_id)` fits the existing order.

## Review draft detail (#57)

`GET /api/v1/reviews/profiles/{profile_id}/versions/{version_id}` returns what
the review page needs to open one draft, in a single call:

```json
{
  "version": { "id": "<uuid>", "client_profile_id": "<uuid>", "version_number": 2,
               "status": "draft", "data": { "...": "the saved draft" },
               "created_at": "...", "approved_by": null, "approved_at": null },
  "client": { "id": "<uuid>", "name": "Maya's Bakery", "created_at": "..." },
  "documents": [ { "id": "<uuid>", "original_filename": "call.txt",
                   "kind": "transcript", "...": "same fields as the documents list" } ]
}
```

`version` has the same shape as the profile versions list. `documents` are the
client's source documents (oldest first, no storage key), so the page can show
which file and kind each quote's `document_id` refers to. Any version can be
opened, not only drafts awaiting review. The version is looked up within the
profile: a version of another profile, or an unknown profile or version,
returns `404`. The route is under `/api/v1` already and does not depend on the
profile routes moving there.

## Save reviewer edits (#60)

`POST /api/v1/reviews/profiles/{profile_id}/versions/{version_id}/edits`
accepts only a `changes` map, for example:

```json
{"changes": {"name": "Corrected name", "email": null, "needs/0": "More bookings"}}
```

The version in the URL is the loaded base. A transaction locks the profile and
checks that this is still its latest version, in `draft` or `in_review` with no
approval timestamp. A superseded or decided base returns `409`; a missing or
mismatched profile/version returns `404`. Unknown fields, non-text values,
new/noncanonical list indexes, blank/null list items, and a non-object stored base
return `422`. Scalars
are trimmed and may be cleared to null; no extra email/URL/phone formats are imposed.

The server copies the stored base, applies only permitted corrections, and inserts
an immutable, unapproved version preserving the base's `draft` or `in_review`
status, using the existing version numbering and unique constraint. Success returns
the saved version (`201`). Empty or unchanged changes
still check freshness and return the current base (`200`), without another version;
this supports retry after reverting local changes. Failure rolls back the save.
The generic profile PUT now takes the same parent lock (its JSON contract is unchanged).
Source-draft generation and profile approval already take that lock.

Changed snapshots keep the original `assessment`. For supported rule version 1,
only existing `missing_fields` entries for fields actually changed to a non-null
saved value are removed. Clearing a value retains its existing entry; no new
missing entries are added. This preserves recorded checks, not a recomputation of
current completeness. Legacy null/absent or unknown assessments stay as-is.

Original references and conflict alternatives remain unchanged as historical
evidence. Editing a conflicted scalar does not resolve its conflict. Missing
markers are computed per row during local editing, with conflict markers always
retained, including after save/reload. There is no stored edited-path list or
persistent Reviewer-edited marker. Prior versions remain intact; no migration is
needed. Saving does not approve anything, change the latest-approved profile, or
mark artifacts stale.

Saved-version response models accept retained assessment and populated conflicted
fields; review detail, version history, the inbox and existing approval read those
snapshots without applying generation validation. The source-generation/evidence
validator is unchanged and still requires generated conflicted scalars to be null.
It must not be used to revalidate reviewer-corrected snapshots as generated output.

The review page offers explicit Save, retains local edits on errors, and adopts
the response's version and URL on success, notifying the hash router immediately.
Pending input and an in-flight request
disable Save; a known stale response also disables it and directs the reviewer to
the latest draft in the inbox. Failed requests require a successful retry before
the local save gate clears, even if the edits are reverted.

`draftSaveGate` supplies the save prerequisite for #62: block approval for unsaved
edits, pending input, saving, save failure, known staleness, or noneditable status.
It is not an authorization or conflict-resolution decision. There is no Approve
button or approval-endpoint change in #60. **Approval-time freshness, permissions,
and conflict/field decisions remain #62 and the wider review workflow.** No
navigation guard, autosave or browser storage is added; leaving before a successful
save discards local edits. #66's full acceptance verification remains separate.

## Reject a draft (#63)

`POST /api/v1/reviews/profiles/{profile_id}/versions/{version_id}/reject`
takes a required reason:

```json
{"reason": "Intake belongs to a different client"}
```

The reason is trimmed and must be 1–500 characters (`422` otherwise; unknown keys
are also `422`). The same freshness check as saving edits applies: the version
must be the profile's latest, in `draft` or `in_review`, and unapproved, or the
request returns `409`; a missing or mismatched profile/version returns `404`.

Rejecting updates that version in place: `status` becomes `rejected`, and
`rejection_reason` and `rejected_at` are stored. No new version is created and no
approval fields are set, so the latest-approved profile and artifact staleness are
unchanged. Once set, the reason and time cannot be changed (immutability guard).
Rejected drafts leave the review inbox, and approving a rejected version returns
`409`. Since #62 the signed-in reviewer is stored as `rejected_by`.

The review page shows a Reject button beside Save. It opens a reason form, blocks
an empty reason, warns that unsaved edits will be discarded, and on success shows
the draft as rejected with its reason. Dedicated rejection tests are #64.

For an existing database, apply
`backend/migrations/006_add_profile_version_rejection.sql` after 005.

## Approve a draft (#62)

`POST /api/v1/reviews/profiles/{profile_id}/versions/{version_id}/approve` (no
body) saves the loaded draft, including any saved reviewer edits, as a **new**
version with `status: approved`, `approved_by` (the signed-in user) and
`approved_at`. It returns `201` with `{"version": ..., "newly_stale_artifact_version_ids": [...]}`.
The draft row itself is not rewritten. Artifacts built from older profile versions
are marked stale in the same transaction.

The version must still be the profile's latest, in `draft` or `in_review`, and
unapproved; otherwise `409`. A repeated submit or a second reviewer approving at
the same time therefore gets `409` instead of a second approved copy (the profile
row lock serialises them). A page that missed a newer save, approval or rejection
also gets `409`. An empty version (the `{}` placeholder) is `422`; a missing or
mismatched profile/version is `404`.

**Permissions.** Edit, reject and approve now need a signed-in `reviewer` or
`admin` and the `X-CSRF-Token` header: `401` when signed out, `403` for a viewer
or a missing/wrong CSRF token. The frontend sends the session cookie and token on
these calls and hides the review controls from viewers. Reading drafts and the
inbox is unchanged.

The review page's Approve button sits next to Save. It is disabled until edits are
saved with nothing pending (`draftSaveGate`) and while a request is in flight; on
success the page opens the new approved version.

The older `POST /api/v1/client-profiles/{id}/versions/{vid}/approve` (approves
in place) has the same checks: a signed-in `reviewer` or `admin` with the CSRF
header. It records the signed-in user as `approved_by`; an `approved_by` in the
request body is ignored, and no body is needed. Unresolved source conflicts do not
block approval; the reviewer decides by editing the field before approving.

For an existing database, apply
`backend/migrations/007_add_profile_version_rejected_by.sql` after 006.

## Audit log view (#71)

`GET /api/v1/audit-events` lists recorded audit events, newest first. It is
read-only and **admin only**: `401` when signed out, `403` for a reviewer or viewer.

Query parameters: `limit` (1–100, default 50) and `cursor`. The response is
`{"items": [...], "next_cursor": "..." | null}`; pass `next_cursor` back as
`cursor` for the next, older page. Pages are keyed on `(created_at, id)` rather
than an offset, so events recorded while an admin is reading don't shift pages
or repeat rows. A malformed cursor is `400`.

Each item has the raw event fields (`action`, `actor_id`, `object_type`,
`object_id`, `version_id`, `created_at`) plus readable details: `actor_name`,
`actor_email`, `client_id`/`client_name` (for profiles, documents and jobs),
`version_number` (when the event names a profile version) and
`document_filename` (for uploads). A detail is `null` when the object can no
longer be found.

The frontend page is `#/audit`, linked as **Audit log** in the top bar for admins.

For an existing database, apply
`backend/migrations/010_add_audit_events_created_at_index.sql` after 008.

## Client access administration (#148)

All four endpoints require a signed-in admin. Signed-out requests receive 401;
reviewers and viewers receive 403. PUT and DELETE also require the existing
session cookie and matching X-CSRF-Token header.

| Method | Path | Successful response |
| --- | --- | --- |
| GET | /api/v1/users | 200 with a list of users |
| GET | /api/v1/users/{user_id}/clients | 200 with a list of explicitly assigned clients |
| PUT | /api/v1/users/{user_id}/clients/{client_id} | 200 with the assignment |
| DELETE | /api/v1/users/{user_id}/clients/{client_id} | 204 with an empty body |

GET users returns id, email, display_name and role, ordered by email then ID.
It excludes password hashes and session credentials. GET assigned clients returns
the existing ClientOut fields (id, name, created_at), ordered by case-insensitive
name then ID. A user without assignments has an empty list. Admins' explicit
assignments are listed in the same way as other users' assignments.

PUT and DELETE have no request body. PUT returns user_id, client_id and created_at;
a repeated grant returns the original assignment and creation timestamp. DELETE
also succeeds when the assignment is already absent. An unknown user or client
returns 404, and a malformed UUID returns 422.

Each new grant records client_access_granted; each actual removal records
client_access_revoked. The event and assignment change commit together, so a
failure rolls both back. Repeated requests that leave the assignment unchanged
create no additional events. Access events have object_type client, object_id
equal to the client ID, actor_id equal to the acting admin, and target_user_id
equal to the affected user. The audit API returns target_user_id and resolves the
client's name. Existing event categories have target_user_id null.

Apply 011_add_client_access.sql followed by 012_add_audit_event_target_user.sql
to an existing database before running the updated backend. New databases use
the ORM schema. The composite primary key on client_access is (user_id, client_id);
deleting either referenced record removes its assignments.

These endpoints provide the records and API for the admin screen in #227.
Client-scoped route enforcement is tracked in #149. The shared permission check
can query ClientAccess by user_id and client_id. The admin screen can use GET
users, GET assigned clients and the existing GET clients endpoint, then refresh
assignments after PUT or DELETE.

## Client-scoped access (#149)

Non-admins only reach the clients they are assigned to through the endpoints
above. Admins reach every client without an assignment (#208). The shared check
lives in `backend/src/client_scope.py`, and every client-scoped route calls it
after its role check, so a wrong role still gets 403 first.

- Routes for one client, document, onboarding job, profile, review draft or
  artifact return 404 when the user isn't assigned to its client. The response is
  the same as for a record that doesn't exist, so it doesn't reveal the client.
  Nothing is written.
- `GET /api/v1/clients`, the review inbox and `GET /api/v1/artifacts/stale` list
  only assigned clients' rows. A user without assignments gets empty lists.
- A non-admin who creates a client is assigned to it, recorded as
  client_access_granted with themselves as actor and target user. An admin who
  creates a client gets no assignment.
- Revoking access applies on the user's next request.
- Playbooks are shared across clients and aren't scoped. The audit log is
  admin-only but uses the same filter, so it stays scoped if another role is
  allowed later.

New client-scoped routes should call `ensure_client_access`,
`ensure_profile_access` or `ensure_artifact_access`, or filter lists with
`client_filter`. In tests, `assign_all_clients` assigns a user to every client so
tests of other behaviour aren't affected; `tests/test_client_scope.py` covers the
check itself.
