# AI Usage

This file records how the Operon team used generative AI coding tools, as required by section 8 of the SOEN 490 Code Quality Rubric. It is kept consistent with the AI contribution header at the top of each source file and the AI declaration in each feature or fix pull request.

Every team member is responsible for the code they submit, whether or not AI helped write it. AI-assisted code goes through the same pull request review, automated tests and CI checks as any other code.

## How we declare AI use

- **Source files:** the first line of every `.py`, `.ts` and `.tsx` file states one of the course levels: `No substantial AI-generated code`, `Below 50% AI-generated` or `50% or more AI-generated`.
- **Pull requests:** every feature or fix pull request states a level and lists the AI-assisted files.
- **Commits:** commits that AI helped with carry a short acknowledgement in the message.
- **This file:** lists the tools, the features AI substantially helped build, and traceable examples.

## AI tools used

| Tool | How it was used | Where it is acknowledged |
|---|---|---|
| Claude Code (Anthropic) | Drafting backend and frontend code, tests, debugging, and documentation | Commit messages and co-author trailers, pull requests such as #128, #195 and #300 |
| ChatGPT (OpenAI) | Drafting role checks and their tests | Commits on #283 ("ChatGPT helped draft the role checks and tests") |
| GitHub Copilot | Shared test fixtures; Copilot code review was also requested on some pull requests but did not run because of quota limits | Commit `41958d2` (co-authored by Copilot), #133, #167, #168 |
| OpenAI Codex | Burndown chart workflow branches | Branch `codex/burndown-iteration1` (#83, #84) |

> [CONFIRM] Each member: add any tool you used that is missing here.


## Features AI substantially helped build

Each feature below was built through pull requests that declare AI help, almost all at "50% or more".

| Feature | Story | Main pull requests | Declared level |
|---|---|---|---|
| Document upload and text extraction | US 1.1 (#12) | #89, #90, #91, #95–#103, #109, #110 | 50% or more |
| Versioned client profiles and playbooks, with staleness | US 1.2 (#17) | #113, #118, #119 | 50% or more (#119 undeclared) |
| Model provider and baseline profile extraction | US 2.1 (#23) | #117, #120, #121 | Below 50% (#120); #117 and #121 undeclared |
| Generic vs Brain-assisted prompt comparison | US 2.2 (#27) | #128 | 50% or more (`brain_prompt.py`: Below 50%) |
| Source upload with background onboarding jobs | US 3.1 (#33) | #129, #137, #138, #146, #154, #187 | 50% or more |
| Source-linked draft profile | US 3.2 (#38) | #130, #131, #133, #134 | 50% or more |
| Missing and conflicting information flags | US 3.3 (#42) | #150, #151, #152 | 50% or more |
| Review inbox and draft review page | US 4.1 (#56) | #165, #166, #167, #168, #169 | 50% or more |
| Draft editing with versioned saves | US 4.2 (#58) | #185, #193 | 50% or more |
| Approve and reject drafts | US 4.3 (#61) | #188, #190, #196 | 50% or more (#196); #188 and #190 undeclared |
| Audit trail recording and audit log view | US 4.4 (#69) | #191, #202, #204 | 50% or more |
| Sign-in, invitations and sessions | US 5.1 (#136) | #182, #183 | 50% or more (#183); #182 undeclared |
| Role-based access | US 5.2 (#142) | #283, #285 | 50% or more |
| Limit users to their assigned clients | US 5.3 (#147) | #230, #238, #286, #289 | 50% or more (`ClientAccessPage` files: Below 50%) |
| Redaction and traceable model runs | US 6.2 (#174) | #170, #284 | 50% or more |
| Trustworthy evidence in drafts | US 6.6 (#229) | #172, #236, #239 | 50% or more (#239); #172 "~50% or more" and #236 "~40%" |
| Brain client page (in progress) | US 6.3 (#175) | #290 | 50% or more |

> [CONFIRM] Owners of #117, #119, #121, #182, #188 and #190: these pull requests have no AI declaration. State the level here and in the file headers.

> [CONFIRM] Ririkard: #172 ("~50% or more") and #236 ("~40%") don't use one of the three course levels. Say which level applies, likely "50% or more AI-generated" and "Below 50% AI-generated".

## Traceable examples

The examples below cover more than half of the features listed above. Each says what AI assisted with, how the code was verified, and what problems were found and corrected.

### 1. Redaction before model calls (US 6.2, #170)

AI drafted the redaction layer that swaps each email address and phone number for a numbered token before every model call and restores it in the reply (`backend/src/ai/redaction.py`), along with its tests. The pull request declares 50% or more.

**Verified by:** unit tests for redaction and restoration, and a review by n-noc, who ran it against a synthetic onboarding document. **Problems and corrections:** the review found that phone numbers split across an escaped line break (`\n`) slipped through redaction, and that restoring a number containing a line break could make the JSON reply invalid. Both cases were fixed in follow-up commits on the pull request, with tests added for each.

### 2. Sign-in pages and session handling (US 5.1, #183)

AI helped build the sign-in, invite and session handling in the frontend (`App.tsx`, `auth.ts` and the sign-in pages). The pull request declares 50% or more and lists the AI-assisted files.

**Verified by:** frontend tests and a review by 2Nony3. **Problems and corrections:** the review found two session bugs. A slow initial session check could finish after a successful sign-in and send the user back to the login page, and logging out after the session had already expired showed an error instead of returning to login. Both were fixed and covered by regression tests before 2Nony3 approved. A test configuration value committed by mistake was also reverted.

### 3. Draft editing with versioned saves (US 4.2, #186 and #193)

AI helped write the save path for reviewer edits: corrections are validated, a stale draft is refused with a 409, and the edit is saved as a new version (`review_edits.py`, `draftEdits.ts`, `ReviewDraftPage.tsx`). Both pull requests declare 50% or more.

**Verified by:** backend and frontend tests, and a review by Jana El Madhoun. **Problems and corrections:** the first version (#186) cleared the missing-information and conflict markers for the whole draft as soon as any field was edited. The review asked to keep the original assessment and remove markers only for the edited fields. #186 was closed and the corrected version was merged as #193, with tests that markers survive edits, saves and reloads.

### 4. Review draft page (US 4.1, #167 and #168)

AI helped build the draft detail API and the review page that matches every field to its evidence, flags and source file. Both pull requests declare 50% or more.

**Verified by:** the review acceptance tests (#169) and a review by A1iBA. **Problems and corrections:** the review found that the page called `forEach()` on `needs` and `goals` without checking they were arrays, which would crash the page for a profile saved through the edit API. It also found that the page claimed quotes were matched word for word even for edits that are not re-checked. Both were fixed in the UI pull request (#168).

### 5. Client access admin screen (US 5.3, #238)

AI assisted with parts of the admin screen that grants and revokes client access (`ClientAccessPage.tsx`, `api.ts`) and its tests. The pull request declared 50% or more for all its files together; the file headers record the author's per-file estimate, which is Below 50% for `ClientAccessPage.tsx` and `ClientAccessPage.test.tsx`.

**Verified by:** frontend tests, SonarCloud, and a review by n-noc. **Problems and corrections:** the review found that revoking an admin's assignment wrongly said the admin would lose access, although admins can see every client, and SonarCloud flagged the user ID in an API path. The screen now shows that admins have access to all clients, the ID is validated, and the Sonar check passes.

### 6. Whole-word quote matching (US 6.6, #236)

AI helped change evidence matching so a quote must match whole words, after a quote that only matched part of a word ("is for every") was accepted as evidence (#181). The pull request declares "~40%", which corresponds to Below 50% AI-generated [CONFIRM with Ririkard].

**Verified by:** tests for the three cases in #181, including the original bug and punctuation handling, run without calling a model, and a review by A1iBA. **Problems and corrections:** the earlier matcher (#172) ignored case and spacing but still accepted partial-word matches, which is the bug this pull request corrected. The reviewer also asked for confirmation that the baseline transcripts still produce drafts through the app before closing the issue.

### 7. Model run tracking (US 6.2, #284)

AI helped record the model, prompt version, tokens and time for every run, including the migration, a `RecordingProvider` wrapper, tests and the README section. The pull request declares 50% or more.

**Verified by:** backend tests and a review by Ana Rostam. **Problems and corrections:** while building it, the team found that the redaction wrapper dropped token counts, which was fixed. The review also noted that automatic retries overwrite the previous attempt's calls, tokens and time, which matters for monthly cost limits; this was recorded as a follow-up on #222.

### 8. Prompt comparison study (US 2.2, #128)

Claude Code generated most of the comparison script that runs both prompts and blinds the outputs (`ai/compare.py`) and its tests, and a smaller part of the Brain-assisted prompt (`ai/brain_prompt.py`). The pull request declared 50% or more overall; the file headers are 50% or more for `compare.py` and the three test files, and Below 50% for `brain_prompt.py`.

**Verified by:** tests that check the prompts differ only in the added context and that paired outputs are saved and blinded, plus blinded scoring against hand-written reference answers. **Problems and corrections:** [CONFIRM: describe any problem found in the AI-generated code, or remove this sentence.]

## Keeping this file current

Add an entry when a pull request adds or changes a substantive feature with substantial AI help. Use the same level as the pull request and the file headers.
