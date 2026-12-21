# Overall Architecture and Class Diagrams

## 1. Purpose and scope

Operon is an internal application for client onboarding and human review of AI-generated drafts. Brain stores versioned client knowledge and evidence; Workforce runs onboarding jobs; Command Center supplies identity, permissions, review and audit history. These are areas of one modular monolith, not independently deployed services.

AI output remains a draft until an authorized person approves an exact version. Approving does not send messages, publish ads or configure external tools. Source documents are evidence, not instructions. Use synthetic or de-identified data in the repository.

**Verified against `main` at [`73ca76d`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7).** Implemented means present in this code snapshot; it does not imply production deployment. Pending PRs are excluded.

## 2. High-level architecture

```mermaid
flowchart TB
    Browser[React and TypeScript frontend]
    Routes[FastAPI routers under /api/v1]
    Auth[auth.py and client_scope.py]
    Reviews[review_edits.py and approvals.py]
    Brain[Extraction, source validation and profile flags]
    Jobs[onboarding_jobs.py embedded worker and background tasks]
    Audit[audit.py]
    DB[(PostgreSQL and SQLAlchemy)]
    Storage[DocumentStorage / LocalFileStorage]
    Provider[ModelProvider via RedactingProvider]
    Ollama[OllamaProvider]
    Gemini[GeminiProvider]
    Browser --> Routes
    Routes --> Auth
    Routes --> Reviews
    Routes --> Brain
    Routes --> Jobs
    Reviews --> Audit
    Jobs --> Brain
    Jobs --> Audit
    Brain --> Storage
    Jobs --> Provider
    Provider --> Ollama
    Provider --> Gemini
    Routes --> DB
    Reviews --> DB
    Brain --> DB
    Jobs --> DB
    Auth --> DB
    Audit --> DB
```

| Layer | Implemented components | Responsibility |
|---|---|---|
| Presentation | React pages, hash routing in `router.ts`, API calls in `api.ts` and `auth.ts` | Collect input, render responses and hide unavailable or unauthorized navigation |
| Entry points | `main.py`, `routers/*.py`, embedded worker/background tasks | Validate requests, enforce identity/role/client scope and call services |
| Services | `auth.py`, `client_scope.py`, `review_edits.py`, `approvals.py`, `audit.py`, extraction, flags, source persistence, versioning and staleness | Shared business rules; routes own transaction completion |
| Persistence/adapters | SQLAlchemy session/models, `DocumentStorage`, `ModelProvider` | Database, original files and provider calls; there is no repository layer |
| Infrastructure | PostgreSQL 17, document volume, external Ollama or configured Gemini service | Durable data and model execution |

### Service boundaries

- `routers/reviews.py` exposes review inbox/detail, edits, rejection and approval. It checks `ReviewerUser` and profile access before invoking services.
- `review_edits.py` validates corrections, locks the editable head and appends a version only when content changes. Rejection records its reason, signed-in reviewer and timestamp on the existing draft.
- `approvals.py::approve_version()` is implemented and shared by profile, playbook, artifact and review-screen approval routes. It checks status/current version, locks relevant records, stamps the signed-in approver, marks dependent artifacts stale and stages one approval event. Profile approval creates a new approved version; playbook/artifact approval stamps the existing version. Routes commit through `routers/errors.py::commit_or_http_error()`.
- `audit.py::record_audit_event()` stages the event in the action's transaction. `routers/audit_events.py` exposes an admin-only read API.
- `auth.py` provides session and role dependencies; `client_scope.py` provides client filtering and access checks. These are implemented services.
- `versioning.py` shares `next_version()` and `get_latest_approved()`. Artifact creation still checks/locks its inputs in `routers/artifacts.py::_lock_and_check_inputs()`; approval rechecks artifact staleness in `approvals.py`. A single worker-reusable artifact creation input service is not yet implemented.

## 3. Runtime and deployment lifecycle

| Development component (`compose.yaml`) | Current behavior |
|---|---|
| `frontend` | Vite on 5173; `/api` proxy targets the backend |
| `api` | FastAPI on 8000; embedded worker thread plus background tasks |
| `db` | PostgreSQL 17; persistent `db_data`; 5432 published on localhost for local tests |
| `document_storage` | Persistent uploaded originals mounted at `/code/storage` |
| Model runtime | Ollama outside Compose, commonly on the host; the application also supports configured Gemini |

```mermaid
sequenceDiagram
    participant UI as Add sources / Draft progress
    participant API as API routes
    participant DB as PostgreSQL
    participant Worker as Embedded job runner
    participant Model as ModelProvider
    UI->>API: Upload transcript and intake
    API->>DB: Save document metadata and upload event
    UI->>API: Start onboarding job
    API->>DB: Save pending job and initiating user
    API-->>UI: 201 new job / 200 existing pair
    Worker->>DB: Claim job with lease
    Worker->>Model: Generate and validate source-linked draft
    Model-->>Worker: Response and usage metadata
    Worker->>DB: Save draft, result version, usage and audit event
    UI->>API: Poll job status
    API-->>UI: Pending / running / completed / failed
```

Jobs survive restarts because the pending row is committed before execution; expired leases are recovered. Retryable failures use delayed retries up to `JOB_RETRY_ATTEMPTS`. Job-level model metadata includes provider/model, prompt version, calls, tokens and duration. There is no separate `AgentRun` table or standalone worker container yet. `MAX_CONCURRENT_JOBS` appears in the production sketch but is not read by application configuration.

`compose.prod.yaml` and `Caddyfile` remain a production sketch: Caddy forwards `/api*` and `/health` to the backend and other traffic to the built frontend. The database uses a named volume. The app uses the restricted `operon_app` role and disables startup table creation; schema setup uses the migrator role (`db_roles.py`, `create_schema.py`). Production upload persistence, final hosting, HTTPS/cookie configuration and tested backup/restore procedures must still be completed before real use; a backups mount alone is not a verified restore procedure. The production sketch exposes port 80 and does not itself establish a completed HTTPS deployment.

## 4. Domain boundaries and implementation status

### Brain

**Implemented:** clients; original source documents with type/size checks and SHA-256 fingerprints; PDF/Markdown/TXT extraction; immutable profile/playbook/artifact version content and numbering; source document IDs and exact quotes validated before saving source-linked drafts; missing-field/conflict assessment; latest-approved input selection; stale marking for dependent artifacts. Flagging was delivered by `v0.3` and is on `main`, not an unmerged flagging branch.

Review metadata may change separately from immutable content. Profile versions store `approved_by` and `rejected_by` foreign keys to users. Playbook/artifact `approved_by` columns remain nullable UUIDs without database foreign keys, although their approval routes derive the value from the signed-in user.

### Workforce

**Implemented:** onboarding jobs, pair deduplication, leases/recovery/retries, source extraction, schema/evidence validation and one repair attempt for invalid generation, saving result versions, model-call usage metadata and email/phone redaction. `get_provider()` returns a redacting wrapper around Ollama or configured Gemini; tests supply fake providers. Redaction of email/phone does not guarantee removal of every kind of personal information.

**Planned:** common `Agent` interface/classes, independent per-attempt `AgentRun` records, standalone worker deployment and a shared concurrency limit. Launch Preparation and Communication agents remain Release 2 targets; Early Performance remains conditional future work. An implemented placeholder page or artifact API does not mean these agents exist.

### Command Center

**Implemented:** `User`, `Invitation`, `UserSession`, `LoginAttempt`, `ClientAccess`, `AuditEvent`; sign-in/out, one-time invitation acceptance, Argon2 password hashes, server-side session/token hashes, CSRF checking for authenticated writes, failed-login throttling, role and client access enforcement, explicit human approval/rejection, review edits and admin audit browsing.

Audit actions are `upload`, `job_started`, `job_requeued`, `draft_created`, `edit`, `approve`, `reject`, `client_access_granted`, `client_access_revoked`. Events contain actor, action, object type/ID, optional version/target user and timestamp. Database triggers prohibit update, delete and truncate. Worker draft events use the job's initiating user when present; legacy jobs without that identity skip the event rather than invent an actor. Audit browsing is admin-only, not reviewer-accessible.

**Planned:** separate per-field `FieldDecision` and cross-kind `ApprovalDecision` entities. The current system has no requirement to fill one `FieldDecision` row per flag before approval. Do not describe this planned conflict gate as enforced. User role editing via `PATCH /users/{id}` is also not implemented.

### Implemented endpoints

All business routes use `/api/v1`. `/health` is the public liveness exception; FastAPI documentation/schema endpoints are `/api/v1/docs` and `/api/v1/openapi.json` (the default `/redoc` documentation UI is also enabled).

A = Admin; R = Reviewer; S = Staff; Any = any signed-in role. Client-scoped routes also require assignment for non-admins, with inaccessible/missing clients represented as `404`. Role mismatch is `403`; missing/invalid sessions are `401`. The table reflects dependencies in `main`, not intended future access.

| Method | Endpoint | Role | Purpose |
|---|---|---|---|
| GET | `/health` | Public | Liveness |
| GET | `/api/v1/status` | A | Database and Ollama connectivity |
| GET | `/api/v1/ollama/test` | A | Model connectivity smoke prompt |
| POST | `/api/v1/artifacts` | A, R | Create an artifact and its first draft version, pinned to approved inputs. |
| POST | `/api/v1/artifacts/{artifact_id}/versions` | A, R | Regenerate/edit an artifact as a NEW version (how a stale one is re-reviewed). |
| GET | `/api/v1/artifacts/stale` | A, R | Stale versions awaiting re-review. |
| GET | `/api/v1/artifacts/{artifact_id}/versions` | A, R | Full history, oldest first, including stale and rejected versions. |
| POST | `/api/v1/artifacts/{artifact_id}/versions/{version_id}/approve` | A, R | Approve the latest open version, but only if its inputs are still current. |
| GET | `/api/v1/audit-events` | A | Return recorded events newest first. Admins only. |
| POST | `/api/v1/auth/login` | Public | Sign in. Wrong email, wrong password and deactivated account all give the same answer. |
| POST | `/api/v1/auth/logout` | Any + CSRF | Sign out. Needs the CSRF header like any other POST. |
| GET | `/api/v1/me` | Any | Who is signed in, and with which role. |
| POST | `/api/v1/users/invite` | A | Admins only. Creates a one-time invite and returns its token once. |
| POST | `/api/v1/auth/accept-invite` | Public | Public. Turns a valid invite token into an account. Sign in afterwards. |
| GET | `/api/v1/users` | A | List users for the admin's client-assignment screen. |
| GET | `/api/v1/users/{user_id}/clients` | A | List a user's explicit assignments, including an empty list. |
| PUT | `/api/v1/users/{user_id}/clients/{client_id}` | A | Grant access, returning the existing assignment when already granted. |
| DELETE | `/api/v1/users/{user_id}/clients/{client_id}` | A | Revoke an assignment. Repeated revokes succeed for existing users and clients. |
| POST | `/api/v1/client-profiles` | A, S | Create a new client profile and its first version. |
| PUT | `/api/v1/client-profiles/{profile_id}` | A, R | Create a new immutable version of a client profile instead of overwriting. |
| POST | `/api/v1/client-profiles/{profile_id}/source-drafts` | A, S | Save a generated draft only when its evidence matches stored client text. |
| GET | `/api/v1/client-profiles/{profile_id}/versions` | A, R | Return all versions of a client profile, oldest first. |
| GET | `/api/v1/client-profiles/{profile_id}/latest-approved` | A, R, S | Return the highest approved version number, regardless of approval time. |
| POST | `/api/v1/client-profiles/{profile_id}/versions/{version_id}/approve` | A, R | Approve the latest open version through the shared approval service. |
| POST | `/api/v1/clients` | A, S | Create a new client. A non-admin creator is assigned to it, or they couldn't open it. |
| GET | `/api/v1/clients` | A, R, S | Return the user's clients, sorted by name, for pickers such as the upload screen. |
| GET | `/api/v1/clients/{client_id}` | A, R, S | Return a client by ID. |
| GET | `/api/v1/clients/{client_id}/profile-versions` | A, R | Return all profile versions belonging to an accessible client. |
| GET | `/api/v1/clients/{client_id}/documents` | A, R, S | Return all documents belonging to a client. |
| POST | `/api/v1/clients/{client_id}/documents` | A, S | Store an uploaded file against a client and record its metadata. |
| POST | `/api/v1/clients/{client_id}/documents/{document_id}/extract` | A, S | Extract and save a client's document text, or return its saved result. |
| GET | `/api/v1/clients/{client_id}/documents/{document_id}/text` | A, R, S | Read saved text without performing extraction; scope lookup to the client. |
| GET | `/api/v1/clients/{client_id}/documents/{document_id}` | A, R, S | Return a document's metadata, only if it belongs to this client. |
| POST | `/api/v1/clients/{client_id}/onboarding-jobs` | A, S | Start a draft from one transcript and one intake document of this client. |
| GET | `/api/v1/clients/{client_id}/onboarding-jobs/{job_id}` | A, S | Return one of this client's onboarding jobs. |
| POST | `/api/v1/playbooks` | A | Create a new playbook and its first version. |
| PUT | `/api/v1/playbooks/{playbook_id}` | A | Create a new immutable version of a playbook instead of overwriting. |
| GET | `/api/v1/playbooks/{playbook_id}/versions` | A, R | Return all versions of a playbook, oldest first. |
| GET | `/api/v1/playbooks/{playbook_id}/latest-approved` | A, R | Return the highest approved version number, regardless of approval time. |
| POST | `/api/v1/playbooks/{playbook_id}/versions/{version_id}/approve` | A | Approve as the signed-in admin and mark dependent artifacts stale. |
| POST | `/api/v1/reviews/profiles/{profile_id}/versions/{version_id}/edits` | A, R | Validate corrections and append a draft, only if the base is still current. |
| POST | `/api/v1/reviews/profiles/{profile_id}/versions/{version_id}/reject` | A, R | Reject the open draft with a short reason; no approved version is created. |
| POST | `/api/v1/reviews/profiles/{profile_id}/versions/{version_id}/approve` | A, R | Save the open (possibly edited) draft as a new approved profile version. |
| GET | `/api/v1/reviews` | A, R | List the latest nonempty draft/in-review profile versions for accessible clients. |
| GET | `/api/v1/reviews/profiles/{profile_id}/versions/{version_id}` | A, R | Return one profile version with its client and that client's documents. |

**Planned APIs:** field decisions, user role editing, agent catalog and per-attempt job runs. There is no `/clients/{id}/audit` API; implemented audit retrieval is `/api/v1/audit-events`. There is no `PUT /clients/{id}/access`; assignments use the user-scoped PUT/DELETE endpoints above.

### Screens

Routes below are browser hash paths (for example `/#/reviews`), not backend endpoints.

| Screen / route | Current status | Main API |
|---|---|---|
| Login `/login`, invitation acceptance `/accept-invite` | Built; public | `/api/v1/auth/login`, `/api/v1/auth/accept-invite`, `/api/v1/me` |
| Command `/` | Built overview with permitted intake navigation | Session identity; role controls navigation |
| Add sources `/sources/new` | Built, Staff/Admin | Clients, documents and onboarding-job creation |
| Draft progress `/sources/draft` | Built; polls the job after Add sources starts it, Staff/Admin | Client onboarding-job status |
| Brain `/brain`, client `/brain/client` | Built; hidden unless `FEATURE_BRAIN=true` | Clients, documents, client profile-version history |
| Review inbox `/reviews`, draft `/reviews/draft` | Built, Reviewer/Admin; evidence/flags, edits, save, approve and reject | `/api/v1/reviews` and nested profile-version routes |
| Invitation administration `/invite` | Built, Admin | `/api/v1/users/invite` |
| Client access `/access` | Built, Admin | Users, clients, user assignments PUT/DELETE |
| Audit log `/audit` | Built, Admin | `/api/v1/audit-events` |
| Status `/status` | Built; backend diagnostics require Admin | `/api/v1/status`, `/api/v1/ollama/test` |
| Workforce `/workforce` | Placeholder; hidden unless `FEATURE_WORKFORCE=true` | Agent catalog/runs not implemented |
| Playbooks UI | Not built | Playbook backend API is implemented |

Brain version history requires Reviewer/Admin even though Staff can read client records and documents; the client page handles its history `403`. Feature flags hide pages and nested routes but do not replace backend authorization. Only Admin can both use intake progress and review a draft, so the progress-page Open draft link is not available to Staff.

### Frontend/backend boundaries

1. React calls the backend through `/api`, never PostgreSQL, file storage or providers directly. Hash routing keeps client-side page navigation out of server route matching.
2. Business endpoints are JSON over HTTP under `/api/v1`; document upload uses `multipart/form-data`. `/health` remains the liveness exception.
3. Login sets the HttpOnly session cookie and readable CSRF cookie. Authenticated writes send `X-CSRF-Token`; the backend validates both the cookie/header match and the session's token hash. Logout revokes the server session. Invitation tokens are single-use and stored as hashes.
4. FastAPI role dependencies run on protected endpoints. `client_scope.py` filters lists and checks client/profile/artifact ownership; Admin bypasses assignments. Public login/accept-invite, liveness and generated API docs are exceptions to authenticated business access.
5. Starting onboarding returns `201` for a new job or `200` for an existing document pair. Add sources navigates to Draft progress, which polls status and displays completion/failure.
6. Errors use FastAPI's `{ "detail": ... }` shape. Common codes include `400`, `401`, `403`, `404`, `409`, `413`, `415`, `422`, `429` (login throttling) and `503` (provider availability/configuration).
7. IDs are UUIDs; stored timestamps use time zones and serialize as ISO 8601.

## 5. Implemented permissions

| Capability | Admin | Reviewer | Staff | Viewer |
|---|---|---|---|---|
| Read clients/documents/latest approved profile | All clients | Assigned clients | Assigned clients | No |
| Create client, upload/extract sources, start/read onboarding jobs | Yes | No | Assigned scope; may create clients | No |
| Read full profile history, review inbox/detail, edit, approve/reject profile drafts | All clients | Assigned clients | No | No |
| Create/version/read/approve artifacts | All clients | Assigned clients | No | No |
| Read playbook versions/latest approved | Yes | Yes | No | No |
| Create/version/approve playbooks | Yes | No | No | No |
| Invite users, list users/assignments, grant/revoke client access | Yes | No | No | No |
| Read audit events and system diagnostics | Yes | No | No | No |
| Read own identity / sign out | Yes | Yes | Yes | Yes |

Admin approval is still an explicit action; a role does not automatically approve data. Role-editing UI/API, per-field decisions and external sending/publishing are not implemented.

## 6. Class diagrams

These diagrams show the implemented model classes and selected scalar fields. Lines describe references rather than ORM relationship properties. Future classes are listed separately below; they are not shown as built.

### Brain models

```mermaid
classDiagram
    direction TB
    class Client {
        UUID id
        string name
        datetime created_at
    }
    class SourceDocument {
        UUID id
        UUID client_id
        string original_filename
        string content_type
        int size_bytes
        string sha256
        string storage_key
        DocumentKind kind
        datetime uploaded_at
    }
    class ExtractedText {
        UUID document_id
        string text
        datetime extracted_at
    }
    class ClientProfile {
        UUID id
        UUID client_id
        datetime created_at
    }
    class ClientProfileVersion {
        UUID id
        UUID client_profile_id
        int version_number
        JSONB data
        datetime created_at
        ReviewStatus status
        UUID approved_by
        datetime approved_at
        string rejection_reason
        datetime rejected_at
        UUID rejected_by
    }
    class Playbook {
        UUID id
        datetime created_at
    }
    class PlaybookVersion {
        UUID id
        UUID playbook_id
        int version_number
        JSONB data
        datetime created_at
        ReviewStatus status
        UUID approved_by
        datetime approved_at
    }
    class Artifact {
        UUID id
        UUID client_id
        string kind
        datetime created_at
    }
    class ArtifactVersion {
        UUID id
        UUID artifact_id
        int version_number
        JSONB data
        UUID client_profile_version_id
        UUID playbook_version_id
        datetime created_at
        ReviewStatus status
        UUID approved_by
        datetime approved_at
        datetime stale_at
        string stale_reason
    }
    Client "1" --> "0..*" SourceDocument
    SourceDocument "1" --> "0..1" ExtractedText
    Client "1" --> "0..*" ClientProfile
    ClientProfile "1" --> "0..*" ClientProfileVersion
    Playbook "1" --> "0..*" PlaybookVersion
    Client "1" --> "0..*" Artifact
    Artifact "1" --> "0..*" ArtifactVersion
    ClientProfileVersion "1" --> "0..*" ArtifactVersion : pinned input
    PlaybookVersion "0..1" --> "0..*" ArtifactVersion : optional input

```

### Workforce models and adapters

```mermaid
classDiagram
    direction TB
    class OnboardingJob {
        UUID id
        UUID client_id
        UUID transcript_document_id
        UUID intake_document_id
        UUID initiated_by
        JobStatus status
        string error
        UUID result_version_id
        int attempts
        datetime lease_expires_at
        datetime next_attempt_at
        datetime created_at
        datetime started_at
        datetime finished_at
        string model_provider
        string model_name
        string prompt_version
        int model_calls
        int prompt_tokens
        int output_tokens
        int model_duration_ms
    }
    class Client
    class SourceDocument
    class ClientProfileVersion
    class User
    class ModelProvider {
        <<protocol>>
        generate(prompt) ModelResponse
    }
    class RedactingProvider
    class OllamaProvider
    class GeminiProvider
    class ModelResponse {
        string text
        string provider
        string model
        int duration_ms
        int prompt_tokens
        int output_tokens
    }
    Client "1" --> "0..*" OnboardingJob
    User "0..1" --> "0..*" OnboardingJob : initiated_by
    OnboardingJob --> SourceDocument : transcript and intake
    OnboardingJob --> ClientProfileVersion : optional result
    OnboardingJob ..> ModelProvider
    ModelProvider <|.. RedactingProvider
    ModelProvider <|.. OllamaProvider
    ModelProvider <|.. GeminiProvider
    RedactingProvider --> ModelProvider : wraps
    ModelProvider ..> ModelResponse

```

### Command Center models

```mermaid
classDiagram
    direction TB
    class User {
        UUID id
        string email
        string display_name
        string password_hash
        Role role
        bool is_active
        datetime created_at
    }
    class Invitation {
        UUID id
        string email
        Role initial_role
        string token_hash
        UUID invited_by
        datetime expires_at
        datetime accepted_at
        datetime created_at
    }
    class UserSession {
        UUID id
        UUID user_id
        string token_hash
        string csrf_token_hash
        datetime created_at
        datetime expires_at
        datetime revoked_at
    }
    class LoginAttempt {
        UUID id
        string email
        datetime attempted_at
    }
    class ClientAccess {
        UUID user_id
        UUID client_id
        datetime created_at
    }
    class AuditEvent {
        UUID id
        UUID actor_id
        UUID target_user_id
        string action
        string object_type
        UUID object_id
        UUID version_id
        datetime created_at
    }
    class Client
    User "1" --> "0..*" UserSession
    User "0..1" --> "0..*" Invitation : invited_by
    User "1" --> "0..*" ClientAccess
    Client "1" --> "0..*" ClientAccess
    User "1" --> "0..*" AuditEvent : actor
    User "0..1" --> "0..*" AuditEvent : target_user
    note for LoginAttempt "Failed attempts are keyed by email, including unknown accounts; no user foreign key."
    note for ClientAccess "Composite user_id/client_id primary key; created_at timestamp."
    note for AuditEvent "Append-only; object_id/version_id are generic identifiers, not client/version foreign keys."
```

### Future design (not implemented)

`Agent`, `OnboardingAgent`, `LaunchPreparationAgent`, `CommunicationAgent`, `EarlyPerformanceAgent`, `AgentRun`, `FieldDecision` and `ApprovalDecision` remain proposed types. Do not infer existing tables, APIs or approval gates from these names.

## 7. Documentation maintenance

At the end of every iteration, complete the [end-of-iteration checklist](https://github.com/FA-Systems-Operon/Operon/wiki/18.-Iterations#end-of-iteration-checklist), including **Check the Architecture page**. Compare against the current `main` commit and update endpoint, permission, screen, service and model descriptions; keep proposed work separate and record the verified commit.

This page is mirrored in `docs/architecture.md` for PR review. When changing architecture documentation, update the repository copy and publish the same text to this wiki page after review.

## Source evidence

- [`backend/src/main.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/main.py)
- [`backend/src/models.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/models.py)
- [`backend/src/auth.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/auth.py)
- [`backend/src/client_scope.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/client_scope.py)
- [`backend/src/approvals.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/approvals.py)
- [`backend/src/review_edits.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/review_edits.py)
- [`backend/src/audit.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/audit.py)
- [`backend/src/routers`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/routers)
- [`backend/src/onboarding_jobs.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/onboarding_jobs.py)
- [`backend/src/profile_flags.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/profile_flags.py)
- [`backend/src/ai/provider.py`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/backend/src/ai/provider.py)
- [`frontend/src/App.tsx`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/frontend/src/App.tsx)
- [`frontend/src/features.ts`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/frontend/src/features.ts)
- [`frontend/src/router.ts`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/frontend/src/router.ts)
- [`compose.yaml`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/compose.yaml)
- [`compose.prod.yaml`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/compose.prod.yaml)
- [`Caddyfile`](https://github.com/FA-Systems-Operon/Operon/tree/73ca76d10d3bdf63af1889c4a40311f5817cbba7/Caddyfile)

AI contribution: 50% or more AI-generated. Documentation drafted with AI assistance and checked against the linked source snapshot.
