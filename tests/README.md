# Shared test data

All data is synthetic. Fixtures are function-scoped; database rows use the
existing isolated `*_test` database and file storage uses `tmp_path`.

- `demo_client`: one persisted client, unchanged for existing tests.
- `client_factory(name="Demo Client")`: create additional independent clients.
- `stored_document(data=..., filename=..., content_type=...)`: create a document
  for `demo_client` and save its bytes in temporary storage. Returns the model.
  Pass `owner=client_factory("Other Client")` to create one for another client;
  both the database association and storage key use that client.
  This deliberately bypasses upload validation for service and legacy-file tests.
- `sample_profile`: a fresh dictionary with business name, industry, and goals.
  It is illustrative data only, not a persisted profile version.
- `tests.sample_data.make_pdf(pages, password=None)`: generate real PDF bytes,
  including blank or encrypted samples. TXT and Markdown samples can be passed
  as bytes to `stored_document`.
- `tests.sample_data.invalid_upload_samples()`: reusable unsupported, invalid
  UTF-8, blank, malformed, and encrypted upload cases with expected statuses.

Existing extraction, upload-rejection, and client-isolation tests exercise these
helpers. Run the suite from the repository root with `pytest`.


## Ingestion regression tests (#55)

Run `python -m pytest tests/test_documents.py -q` for upload, storage integrity,
client association/isolation, retrieval, and rejection checks. Supported TXT,
Markdown, and PDF uploads must retain their original bytes and metadata.
Rejected uploads must provide a clear error, leave no new record or file, and
preserve existing documents, including when an invalid upload reuses a filename.

The existing `.github/workflows/build.yml` runs these tests as part of the full
`pytest --cov --cov-branch --cov-report=xml` suite on PR creation and updates,
using a disposable PostgreSQL service. No separate CI job is needed.

## Versioning regression tests (#21)

The implementation branch is based on `feature/20-Staleness` at `d05ddf2`,
which already includes #19 and the initial staleness tests. Reuse those tests;
this suite adds complete workflow and regression coverage rather than duplicating
all the existing assertions.

| Requirement | Coverage |
| --- | --- |
| Editing approved profiles/playbooks creates a new draft and preserves history | `test_versioning_workflow.py`, `test_latest_approved.py`, `test_version_immutability.py` |
| Approving a newer source marks dependent artifacts stale | `test_versioning_workflow.py`, `test_staleness.py` |
| Latest-approved retrieval never returns a draft | `test_latest_approved.py`, profile/playbook endpoint tests |
| Failed staleness marking rolls back approval | `test_versioning_workflow.py` |
| Test database configuration precedes model imports | `test_test_database_setup.py` (fresh Python subprocess, no DB connection) |
| Existing databases upgrade without losing history | `test_version_review_migration.py` (isolated temporary schemas) |
| Duplicate version numbers are rejected | `test_version_immutability.py`, `test_versioning_workflow.py`, migration tests |

**Meaning of stale:** saving an unapproved correction does not supersede the
current approved source. Approving a higher numbered source version marks its
dependent **artifacts** stale. The older source remains approved history; its
content and approval timestamp do not change. Approving an older version later
does not roll back the current approved source.

Install the backend's locked test dependencies (see `backend/README.md`), set
`TEST_DATABASE_URL` to a dedicated PostgreSQL database ending in `_test`, then run:

```bash
python -m pytest tests/test_versioning_workflow.py tests/test_latest_approved.py \
  tests/test_staleness.py tests/test_version_immutability.py \
  tests/test_test_database_setup.py tests/test_version_review_migration.py -q
# Full CI command, also includes schema and endpoint tests:
python -m pytest --cov --cov-branch --cov-report=xml
```

No `DATABASE_URL` override is needed for tests. The test configuration validates
`TEST_DATABASE_URL` and sets `DATABASE_URL` before importing the models. The
fixture recreates ORM tables in that dedicated test database; never use a database
containing data you need to keep. Migration tests use separate temporary schemas.

The existing Build workflow runs the full suite against PostgreSQL on pull
requests. These test files are automatically included; no extra CI job is needed.
CI installation and collection failures must remain failures, not skipped tests.

Most versioning tests exercise PostgreSQL or HTTP endpoints and are integration
regression tests despite the issue's "unit tests" title. Schema validation tests
are unit tests. Approval identity is supplied by the test API helper; authenticated
reviewer authorization is separate from this issue.

## Source-linked draft acceptance (AT 3.2, #48)

Criterion: given a generated draft profile, when a reviewer opens it, every field
shows a link to the part of the transcript or intake form it came from. The model
is faked, so CI needs no Ollama. Controlled examples: `transcript_1.txt` with a
short intake form, plus an unnamed transcript-only call.

| Criterion part | Evidence |
| --- | --- |
| A generated draft is saved and read back with its references | `test_source_profile_acceptance.py::test_every_saved_field_links_to_its_source_passage` |
| Every populated field (name, each need, each goal) has a reference | same test (populated fields must equal the answer key) |
| Each reference is one of the client's stored documents, and its quote occurs in that document's text | same test (checked against the database) |
| Each reference points to the right document (intake-only facts cite the intake) | same test (quote occurs in no other document; kinds match the answer key) |
| A real quote cited from the wrong document is rejected (422) and not saved | `test_source_profile_acceptance.py::test_real_quote_cited_from_the_wrong_document_is_not_saved` |
| The reviewer sees one link per field to the correct document and quote | `frontend/src/components/DraftSourceView.acceptance.test.tsx` |

Invented quotes, unknown or other clients' documents and missing references are
already covered by `test_profile_sources_api.py` (#40) and `test_source_prompt.py` (#39).

```bash
python -m pytest tests/test_source_profile_acceptance.py tests/test_source_prompt.py \
  tests/test_profile_sources.py tests/test_profile_sources_api.py -q
cd frontend && npm test
```

**Limitation:** "when a reviewer opens it" is verified at component level with
`DraftSourceView`, since the review page (#57) is not built yet. The frontend
example copies the backend's saved data, so update both if the example changes.
Exact quote matching proves provenance, not that the passage supports the value;
that stays a reviewer judgement.

## Missing/conflicting onboarding information (AT 3.3, #49)

The nine mandatory fields are business number, website, domain platform, Meta
Business Manager account, Facebook Page, Instagram, phone number, email, and
business address. Name, needs, and goals remain optional for completeness.
Either document can supply a field; conflicting scalar fields retain both
alternatives and a null value instead of silently choosing a winner.

| Requirement | Evidence |
| --- | --- |
| Server computes missing fields and validates every populated field's references | `test_profile_flags.py` |
| Both conflict values have exact quotes in this client's transcript/intake | `test_profile_flags.py` |
| Wrong client, unknown paths, wrong kinds, duplicate or fabricated evidence cannot save a draft | `test_profile_flags.py`, existing source validation tests |
| Generation through the pinned onboarding job saves flags and returns them through version retrieval | `test_profile_flags_acceptance.py` |
| Failed conflict validation saves no draft; approved history is preserved | same acceptance suite and #43 tests |
| Missing fields and both conflict claims appear beside their fields with correct source links | `frontend/src/components/DraftFlags.acceptance.test.tsx` |
| Legacy/unknown assessment handling, escaped text, group/item warnings, keyboard navigation | `frontend/src/components/DraftFlags.test.tsx` |

The five synthetic cases in `tests/fixtures/onboarding_flags/cases.json` are shared
by backend and frontend tests: a clear conflict, missing information, matching
values, complementary goals, and an uncertain potential disagreement. The reply
is controlled and the expected field lists are written in the fixture. The
backend replaces symbolic source names with stored document UUIDs; the component
checks source navigation through the host callback.

```bash
python -m pytest tests/test_profile_flags.py tests/test_profile_flags_acceptance.py -q
cd frontend
npm test
npm run build
```

The default suite uses a fake provider for deterministic validation and
integration checks. Three opt-in tests run the actual local provider through
uploads, job execution, persistence, and API retrieval. The UI is tested at component level: the full review
page and source-navigation implementation remain #57. The existing production
App does not yet display this component.

For real-model evaluation, start/configure the project's Ollama provider and run
from the repository root with the backend dependencies installed:

```bash
OLLAMA_MODEL=qwen2.5:14b PYTHONPATH=backend .venv/bin/python \
  scripts/evaluate_profile_flags.py > /tmp/operon-flags-evaluation.json
```

Set `OLLAMA_BASE_URL` if the endpoint differs from `http://localhost:11434`.
The command does not automatically load `.env`. The report records the model,
provider, source UUIDs, initial and repair prompt hashes, schema hash, model-call
count, duration, validated synthetic draft, missing/extra flags, and expected
alternatives. The evaluator uses the production generation/repair path. A nonzero exit signals unavailable provider,
invalid output or an answer-key mismatch. Manually inspect interpretation and
quotes as well; these eight cases are a regression sample, not a general accuracy
threshold or sponsor sign-off. See `docs/evaluation/us-3.3-status.md` for the
current evaluation status.


The additional cases in `tests/fixtures/onboarding_flags/additional_cases.json`
cover a phone conflict in prose, equivalent phone formatting, and completeness
when all facts come from one source. They were used during development and are
regression cases, not an independent held-out accuracy study. The evaluator runs
both fixed case files; it does not accept arbitrary source files.

To run the three live job/database checks against an isolated test database:

```bash
OLLAMA_MODEL=qwen2.5:14b OLLAMA_BASE_URL=http://127.0.0.1:11434 \
OLLAMA_TIMEOUT_SECONDS=180 RUN_OLLAMA_TESTS=1 \
TEST_DATABASE_URL='<dedicated PostgreSQL URL ending in _test>' \
  .venv/bin/python -m pytest tests/test_profile_flags_acceptance.py -k real_provider -q
```

As with the existing baseline live-model test, these opt-in functions are
excluded from CI coverage because CI has no Ollama service. They are run
separately and their results are documented in the evaluation status.

## Review inbox and draft detail (AT 4.1, #65)

Criteria: (1) given a draft awaiting review, when a reviewer opens the review
inbox, it is listed with the client name and generation time; (2) given a
reviewer selects it, the detail view shows the evidence and the proposed
profile fields side by side. Drafts are generated the way the app makes them:
both files are uploaded through the API, then the onboarding job drafts them with
a faked model, so CI needs no Ollama.

| Criterion | Evidence |
| --- | --- |
| (1) The awaiting draft is listed with its client name and the time the job saved it; an approved draft and the empty placeholder are not | `test_review_inbox_acceptance.py::test_inbox_lists_the_awaiting_draft_with_client_name_and_time` |
| (1) The inbox row shows the client name and the formatted generation time | `frontend/src/pages/ReviewInbox.acceptance.test.tsx` (criterion 1) |
| (2) Opening the item with the IDs the inbox returned gives the proposed fields, and every quote cites a returned document and occurs in the uploaded file of that kind | `test_review_inbox_acceptance.py::test_selected_draft_opens_with_its_fields_and_evidence` |
| (2) Clicking the row opens the detail page: field list and evidence panel in the same two-column body; choosing a field shows its quote and source document | `ReviewInbox.acceptance.test.tsx` (criterion 2) |
| The frontend's API replies have the real response shape | `test_review_inbox_acceptance.py::test_frontend_fixture_has_the_real_response_shape` against `fixtures/review_inbox/responses.json` |
| Empty state: no drafts gives `[]` and the inbox says so | `test_inbox_is_empty_when_no_draft_awaits_review`; `ReviewInbox.acceptance.test.tsx` (empty) |
| Error state: the inbox says it couldn't load, and Try again loads it | `ReviewInbox.acceptance.test.tsx` (error) |

Detailed filtering, ordering and 404 cases are in `test_reviews.py`, and the page
states in `ReviewInboxPage.test.tsx` and `ReviewDraftPage.test.tsx`.

```bash
python -m pytest tests/test_review_inbox_acceptance.py tests/test_reviews.py -q
cd frontend && npm test && npm run build
```

The frontend test was checked to fail when the inbox shows the wrong client
name or time, links to the wrong draft, drops a field, shows no quotes, loses its
empty message, or Try again does nothing. The backend test has not run locally
yet (Postgres was down); once it is up, confirm it fails when `reviews.py`
returns the client's `created_at` as the generation time, drops the
`data != {}` filter, or returns another client's documents, then revert.

**Limitations:** there is no authentication yet, so "a reviewer" is anyone who
opens the page. "Side by side" is checked in the markup (both columns inside
the two-column body), not visually; the CSS stacks them under 720px.

## Inline field editing (#59; reuse for AT 4.2, #66)

Task #59 covers local editing on the production review detail page only. Editable
statuses are `draft` and `in_review`; historical statuses remain read-only. The
name and nine onboarding fields accept nullable text. Boundary whitespace is
trimmed; clearing a scalar produces null. Existing needs/goals items accept
nonblank text, keeping their saved indexes. No list additions, deletions or
reordering are supported. Empty lists stay empty. No format validation is imposed
on contact/account fields; these rules follow `profile_flags.py` and
`source_prompt.py`, not the generic update endpoint's arbitrary JSON contract.

| Requirement / reusable scenario | Automated coverage |
| --- | --- |
| Clicking a value edits it in the detail view; label selection still opens evidence | `ReviewDraftPage.test.tsx`, `ReviewInbox.acceptance.test.tsx` |
| Every scalar, including absent/missing/conflicted values, is editable in draft/in_review | `ReviewDraftPage.test.tsx` |
| Other statuses stay read-only and still show evidence | `ReviewDraftPage.test.tsx` |
| Enter applies; Escape cancels current typing and restores focus; Tab/Shift+Tab and blur apply valid text; IME Enter does not apply | `InlineDraftField.test.tsx` |
| Blank list input retains text and an accessible error; correction or Escape clears it | `InlineDraftField.test.tsx`, `ReviewDraftPage.test.tsx` |
| Existing list indexes, neighboring entries, original evidence and unknown JSON are preserved | `draftEdits.test.ts`, `draftSources.test.ts`, `ReviewDraftPage.test.tsx` |
| Track original version identity, changed paths, original/current values and absent versus null keys; repeated edits compare to the loaded original | `draftEdits.test.ts` |
| Applied changes suppress only a filled row's missing marker; untouched and unresolved-conflict markers remain; original evidence and local edited values are labelled; full revert restores the original display | `ReviewDraftPage.test.tsx` |
| Conflicted scalar input starts empty rather than from joined alternatives; both original claims remain visible after correction | `ReviewDraftPage.test.tsx` |
| Original API reply is unchanged and editing sends no mutation request | `ReviewDraftPage.test.tsx`, `ReviewInbox.acceptance.test.tsx` |
| Leaving/reopening or opening another version resets applied edits, invalid text and dirty state | `ReviewInbox.acceptance.test.tsx` |

Paths above are under `frontend/src/` (helper), `frontend/src/components/`, or
`frontend/src/pages/` as appropriate. The production navigation tests reuse
`tests/fixtures/review_inbox/responses.json`; page tests use a synthetic draft with
missing and conflicting fields. Existing evidence, loading/error, retry and
late-response regressions remain in the page and source suites.

Run with Node 24 and locked dependencies, from `frontend`:

```bash
npm ci --ignore-scripts
npx vitest run src/draftEdits.test.ts src/components/InlineDraftField.test.tsx \
  src/components/draftSources.test.ts src/pages/ReviewDraftPage.test.tsx \
  src/pages/ReviewInbox.acceptance.test.tsx
npm test
npm run build
```

The local session stores `base` (client/profile/version IDs, version number and
created timestamp), `originalData`, `currentData`, and `changes[path]` with
`originalPresent`, `originalValue` and `currentValue`. Applied changes are separate
from editor callbacks: `onApply(path, text)`, `onPendingChange(path, {text, error} | null)`
and `onSelect()`. The page tracks pending fields separately, so a future save flow
can account for unapplied/invalid input. A full revert restores original key
presence. An empty edit on an absent or malformed scalar is a no-op, preserving
legacy data; a nonempty correction replaces only that field.

Per-row marker updates are display-only: saved assessment, conflicts, references
and approval metadata are not changed. Original evidence does not automatically
verify a reviewer correction. There is only an unsaved-local-changes notice, with
no navigation guard, browser storage, saving, recomputation or approval gate.

For #66, reuse these local scenarios with #60's save scenarios below and #62's
future approval action. Persistence and approval are outside #59. The
source-draft validator requires conflicted scalar values to remain null and cannot
be used unchanged to save a corrected non-null value while retaining its original
conflict. Generic PUT also accepts arbitrary JSON and does not establish a current
assessment or a conflict-resolution guarantee.

Manual browser checks remain necessary for real Tab/Shift+Tab/blur focus movement,
IME behavior, visible focus and error announcement, long values and evidence,
and the responsive layout below 720px. jsdom interaction checks do not prove
browser layout, assistive-technology behavior or full #66 persistence acceptance.

## Save draft edits (#60; reuse for AT 4.2, #66)

These are focused implementation/regression checks, not completion of #66.

| Requirement | Tests |
| --- | --- |
| Save corrections, reopen the returned version, preserve old snapshots, evidence and unresolved conflicts; retain the original assessment except existing missing entries for actual non-null corrections | `test_review_edits.py::test_save_appends_draft_and_reload_keeps_corrections_and_original_history`; `test_save_preserves_untouched_missing_fields_and_conflicts`; `ReviewDraftPage.test.tsx` save/reopen scenario |
| Clearing a value retains existing missing entries, without adding new ones; unchanged paths keep their recorded checks | `test_clearing_a_field_keeps_existing_missing_markers_without_adding_entries`; `test_save_does_not_remove_missing_claim_for_an_unchanged_path`; page missing-marker/clear scenarios |
| Kept assessment plus a populated conflicted field passes read models, version history/detail, inbox, repeat save, existing approval, latest-approved and artifact-input reads | `test_saved_conflict_correction_passes_read_models_inbox_and_existing_approval` |
| Nullable scalars, nonblank existing list items, restricted paths/types/metadata; reject invalid saves atomically; non-object base returns a clean 422 | `test_review_edits.py` validation cases, including `test_nonobject_base_data_returns_clean_422_without_writing` |
| Reject superseded/decided versions without writing | `test_save_from_superseded_version_returns_409_without_writing`; `test_decided_or_stale_version_cannot_be_saved`; page `409` scenario |
| Serialize competing saves and hold the parent lock until transaction end | `test_simultaneous_saves_have_one_winner_and_one_stale_response`; `test_save_holds_parent_lock_until_the_transaction_finishes` |
| Storage failures roll back; frontend network/server/validation errors retain corrections and allow retry | `test_storage_failure_rolls_back_the_entire_save`; page failure/retry scenarios |
| Pending/invalid typing, saving, failure and known stale state block the local save prerequisite for approval | `draftSave.test.ts`; page pending/saving/failure/stale scenarios |
| Saved version becomes the next save's base and the reload destination, including in the app's hash router | page second-save scenario; `ReviewDraftSave.test.tsx` |
| Save confirmation survives the route change without another draft fetch, even when reads are unavailable; opening another version clears the confirmation and prior load errors | `ReviewDraftSave.test.tsx` |
| Late replies do not navigate after leaving; duplicate submissions are prevented | page late-response and saving scenarios |

The save/reload test covers both `draft` and `in_review` and asserts the new version
preserves that status. The app route test observes `useRoute` directly without
injecting a hashchange event; the save flow must notify the router itself.
The app save test also covers a second save, navigation back to an older version,
and fresh loading on reopen. A late save reply after opening another version must
not change that version or its route.

No edited-path metadata is stored. Conflict markers remain before/after save and
reload because editing does not resolve conflicts. Generation conflict validation
remains strict and separate from saved-version reads; the boundary is covered by
`test_generation_conflict_validator_stays_strict_for_reviewer_corrected_values`.

Run with the existing isolated PostgreSQL `*_test` database and locked dependencies:

```bash
python -m pytest tests/test_review_edits.py tests/test_reviews.py tests/test_versioning_workflow.py -q
cd frontend
npm test
npm run build
```

`draftSaveGate` only establishes the local save prerequisite. Approval-time server
freshness, reviewer permission, conflict decisions and the Approve action remain
#62; #66 can extend these scenarios through that action. A missing save error does
not establish that a version is still current when someone later approves it.
The old generic PUT remains an arbitrary-JSON interface, now sharing the parent
lock; it does not acquire this endpoint's validation or expected-version contract.

## Audit trail logging (AT 4.4, #72)

`test_audit_trail_acceptance.py` signs in two distinct users, uploads synthetic
source files, runs onboarding with a fake model, and approves or rejects the
resulting draft through the review API.

- Job start and draft creation are attributed to the signed-in uploader.
- Approval records the reviewer and the new approved version.
- Rejection records the reviewer and the rejected draft version.
- Each event is persisted exactly once for its action and object, with a
  timestamp inside the workflow window.

The audit history API from #71 returns those events to an admin and denies
access to reviewers and viewers.

## Approve or reject drafts (#64, AT 4.3 #67)

`test_review_reject.py` checks persisted rejection state/reason and no approval.
`test_review_decisions_acceptance.py` and `ReviewDraftDecisions.acceptance.test.tsx`
cover saved-edit approval as a new version and rejection with a saved reason.
Run `python -m pytest tests/test_review_reject.py tests/test_review_decisions_acceptance.py -q`
against the isolated `*_test` PostgreSQL database; then `cd frontend && npm test && npm run build`.

## Client access administration (#148)

Run the focused database and API checks against the configured test database.

```bash
python -m pytest -q tests/test_client_access.py tests/test_client_access_api.py
```

The database tests cover unique user/client pairs, foreign keys, timestamps,
cascade cleanup and rerunnable migration 011. API tests use real sign-in and
CSRF checks for admin grants, revokes and listing. They verify repeated requests,
missing records, isolation between assignments, transaction rollback and audit
attribution, plus migration 012 with an existing event.

## Users only see their assigned clients (AT 5.3, #228)

`test_client_access_acceptance.py` tells the end-to-end story. An admin creates
Clients A and B and assigns each its own staff member and reviewer through the
#148 endpoints. Each client's staff member then uploads both files and starts the
onboarding job (faked model, as in AT 4.1), so every record comes from the API.
"User A" means A's staff member and A's reviewer together: since #285, jobs are
staff-only and reviews reviewer-only, so no single non-admin role sees all of them.

| Criterion | Evidence |
| --- | --- |
| Given: each user is assigned to its own client only | `test_each_team_is_assigned_to_its_own_client_only` |
| (1) The client list, documents, job, profile versions, review inbox and review draft show only Client A's records | `test_criterion_1_user_a_sees_only_client_a` |
| (1) None of Client B's IDs, nor its name, appears in any of those responses | `test_criterion_1_no_view_of_user_a_mentions_client_b` |
| (1) The audit log shows User A nothing: it is admin-only (#71) and returns 403 | `test_criterion_1_user_a_cannot_open_the_audit_log` |
| (2) Each of B's records (client, documents, document text, job, profile versions, review draft) is 404 for User A, though the admin opens it | `test_criterion_2_client_b_records_opened_by_id_are_not_found` |
| (2) B's job or draft under A's own client or profile is still 404 | `test_criterion_2_client_b_ids_under_client_a_paths_are_not_found` |
| (2) Editing, rejecting or approving B's draft (by the review and profile routes, and under A's profile) is 404 and changes no rows | `test_criterion_2_user_a_cannot_change_client_b_draft` |
| (3) The admin sees both clients in the client list, inbox, documents, drafts and audit log | `test_criterion_3_admin_sees_both_clients` |
| Revoking A's access through #148 empties User A's lists and makes A's records 404; B's team is unaffected | `test_revoking_access_removes_client_a_from_user_a` |
| (4) Evidence for the issue | output of the first command below |

`test_client_scope.py` (#149) checks every client-scoped route one by one
(unassigned 404 that looks like a missing record, assigned, admin), so this file
does not repeat those route-by-route checks.

```bash
python -m pytest tests/test_client_access_acceptance.py -v
python -m pytest tests/test_client_access_acceptance.py tests/test_client_scope.py -q
```

Each test was checked to fail when its check is removed, then reverted:
without `client_filter` on `GET /clients` or on the review inbox (criterion 1),
without the access check on the job route or on review approve (criterion 2),
without the admin bypass in `client_filter` (criterion 3), and when revoke
deletes nothing (revoke).

**No frontend acceptance test.** The frontend tests run against a fake `fetch`,
so a test that grants access on the admin screen and then reads the client list
would only check the fake's replies. Which clients a user sees is decided by the
API, which this file tests. The admin screen's calls to the #148 endpoints are
covered in `frontend/src/pages/ClientAccessPage.test.tsx`.

**Limitations:** jobs and profiles have no list endpoint, so they are opened by
ID. Profiles are read as the reviewer: staff can only open a profile's latest
approved version, and these drafts are not approved. The audit log is not
client-filtered for non-admins because they cannot open it at all. There is no
browser-level check of the nav or pages.

## Database roles and peppered passwords (AT 5.5, #217)

`test_data_access_acceptance.py` checks both criteria. The access policy is the
role table under "Production database roles" in `backend/README.md`, plus
`SECRET_COLUMNS` in `backend/src/db_roles.py`. `POLICY` in the test file restates
it one action per row, so the `-v` output reads like the policy. Roles run
against the scratch database from `test_db_roles.py` (#214).

| Criterion | Evidence |
| --- | --- |
| (1) `operon_migrator` can create, alter and drop tables | `test_criterion_1_each_role_can_do_only_what_the_policy_allows[migrator can ...]` |
| (1) `operon_app` can read, insert, update and delete rows, but can't create (even temporary), alter, drop or empty tables | same test, `[app ...]` rows |
| (1) `operon_support` can read rows, but can't change data or tables | same test, `[support ...]` rows |
| (1) The app can read stored credentials to sign people in; support can't read any `SECRET_COLUMNS` column or `SELECT *` from users | same test, `[... read users.password_hash]` etc. |
| (2) A user created through invite and accept-invite gets a stored hash that is marked peppered, is Argon2id, and contains neither the password nor the pepper | `test_criterion_2_the_stored_hash_is_argon2id_and_hides_the_secrets` |
| (2) That hash verifies, and the user can sign in, with the configured pepper | `test_criterion_2_the_hash_verifies_with_the_configured_pepper` |
| (2) The same password fails with no pepper or a wrong pepper, both directly and at sign-in | `test_criterion_2_the_right_password_fails_without_the_right_pepper[no pepper / wrong pepper]` |
| (2) A copy of the hash alone can't check the password with plain Argon2id | `test_criterion_2_a_copied_hash_alone_cannot_check_the_password` |
| Evidence for the issue | output of the first command below |

```bash
python -m pytest tests/test_data_access_acceptance.py -v
python -m pytest tests/test_data_access_acceptance.py tests/test_db_roles.py tests/test_auth.py -q
```

Attach the output of the first command to #217. The password and pepper are
generated in each test, and checks become booleans before they are asserted, so
neither appears in the output, even on failure. Don't add `--showlocals` (`-l`)
to that command: it prints local variables, including both.

Each criterion was checked to fail under a temporary in-memory patch and pass
again without it: when support can read the credential columns (5 rows fail),
when support is granted writes on `clients` (3 rows fail), and when the pepper
is not applied (4 criterion-2 tests fail).

Edge cases stay in `test_db_roles.py`: support's read-only session setting (the
matrix turns it off to check the grants themselves), columns and tables added
later, who may connect, and how role passwords are sent. `test_auth.py` covers
the pepper code paths, such as upgrading old hashes at sign-in.

**Limitations:** the roles are tested in a scratch database, not production. With
`trust` authentication in local Postgres, role passwords aren't checked, so
nothing here depends on a wrong role password being refused. The permission
checks still apply. Production refuses to start without a `PASSWORD_PEPPER` of
32 or more characters (`src/config.py`); these tests set a generated one.
