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
| Claude Code (Anthropic) | Drafting backend and frontend code, tests, debugging, and documentation | Commit messages and co-author trailers, pull requests such as [#128](https://github.com/FA-Systems-Operon/Operon/pull/128), [#195](https://github.com/FA-Systems-Operon/Operon/pull/195) and [#300](https://github.com/FA-Systems-Operon/Operon/pull/300) |
| ChatGPT (OpenAI) | Drafting role checks and their tests | Commits on [#283](https://github.com/FA-Systems-Operon/Operon/pull/283) ("ChatGPT helped draft the role checks and tests") |
| GitHub Copilot | Shared test fixtures; Copilot code review was also requested on some pull requests but did not run because of quota limits | Commit [`41958d2`](https://github.com/FA-Systems-Operon/Operon/commit/41958d2c5f23cd383e61e1e0b63c58e77a51a1e4) (co-authored by Copilot), [#133](https://github.com/FA-Systems-Operon/Operon/pull/133), [#167](https://github.com/FA-Systems-Operon/Operon/pull/167), [#168](https://github.com/FA-Systems-Operon/Operon/pull/168) |
| OpenAI Codex | Burndown chart workflow branches | Branch `codex/burndown-iteration1` ([#83](https://github.com/FA-Systems-Operon/Operon/pull/83), [#84](https://github.com/FA-Systems-Operon/Operon/pull/84)) |

> [CONFIRM] Each member: add any tool you used that is missing here.


## Features AI substantially helped build

Each feature below was built through pull requests that declare AI help, almost all at "50% or more".

| Feature | Story | Main pull requests | Declared level |
|---|---|---|---|
| Document upload and text extraction | US 1.1 ([#12](https://github.com/FA-Systems-Operon/Operon/issues/12)) | [#89](https://github.com/FA-Systems-Operon/Operon/pull/89), [#90](https://github.com/FA-Systems-Operon/Operon/pull/90), [#91](https://github.com/FA-Systems-Operon/Operon/pull/91), [#95](https://github.com/FA-Systems-Operon/Operon/pull/95)–[#103](https://github.com/FA-Systems-Operon/Operon/pull/103), [#109](https://github.com/FA-Systems-Operon/Operon/pull/109), [#110](https://github.com/FA-Systems-Operon/Operon/pull/110) | 50% or more |
| Versioned client profiles and playbooks, with staleness | US 1.2 ([#17](https://github.com/FA-Systems-Operon/Operon/issues/17)) | [#113](https://github.com/FA-Systems-Operon/Operon/pull/113), [#118](https://github.com/FA-Systems-Operon/Operon/pull/118), [#119](https://github.com/FA-Systems-Operon/Operon/pull/119) | 50% or more ([#119](https://github.com/FA-Systems-Operon/Operon/pull/119) undeclared) |
| Model provider and baseline profile extraction | US 2.1 ([#23](https://github.com/FA-Systems-Operon/Operon/issues/23)) | [#117](https://github.com/FA-Systems-Operon/Operon/pull/117), [#120](https://github.com/FA-Systems-Operon/Operon/pull/120), [#121](https://github.com/FA-Systems-Operon/Operon/pull/121) | 50% or more ([#117](https://github.com/FA-Systems-Operon/Operon/pull/117), [#121](https://github.com/FA-Systems-Operon/Operon/pull/121)); Below 50% ([#120](https://github.com/FA-Systems-Operon/Operon/pull/120)) |
| Generic vs Brain-assisted prompt comparison | US 2.2 ([#27](https://github.com/FA-Systems-Operon/Operon/issues/27)) | [#128](https://github.com/FA-Systems-Operon/Operon/pull/128) | 50% or more (`brain_prompt.py`: Below 50%) |
| Source upload with background onboarding jobs | US 3.1 ([#33](https://github.com/FA-Systems-Operon/Operon/issues/33)) | [#129](https://github.com/FA-Systems-Operon/Operon/pull/129), [#137](https://github.com/FA-Systems-Operon/Operon/pull/137), [#138](https://github.com/FA-Systems-Operon/Operon/pull/138), [#146](https://github.com/FA-Systems-Operon/Operon/pull/146), [#154](https://github.com/FA-Systems-Operon/Operon/pull/154), [#187](https://github.com/FA-Systems-Operon/Operon/pull/187) | 50% or more |
| Source-linked draft profile | US 3.2 ([#38](https://github.com/FA-Systems-Operon/Operon/issues/38)) | [#130](https://github.com/FA-Systems-Operon/Operon/pull/130), [#131](https://github.com/FA-Systems-Operon/Operon/pull/131), [#133](https://github.com/FA-Systems-Operon/Operon/pull/133), [#134](https://github.com/FA-Systems-Operon/Operon/pull/134) | 50% or more |
| Missing and conflicting information flags | US 3.3 ([#42](https://github.com/FA-Systems-Operon/Operon/issues/42)) | [#150](https://github.com/FA-Systems-Operon/Operon/pull/150), [#151](https://github.com/FA-Systems-Operon/Operon/pull/151), [#152](https://github.com/FA-Systems-Operon/Operon/pull/152) | 50% or more |
| Review inbox and draft review page | US 4.1 ([#56](https://github.com/FA-Systems-Operon/Operon/issues/56)) | [#165](https://github.com/FA-Systems-Operon/Operon/pull/165), [#166](https://github.com/FA-Systems-Operon/Operon/pull/166), [#167](https://github.com/FA-Systems-Operon/Operon/pull/167), [#168](https://github.com/FA-Systems-Operon/Operon/pull/168), [#169](https://github.com/FA-Systems-Operon/Operon/pull/169) | 50% or more |
| Draft editing with versioned saves | US 4.2 ([#58](https://github.com/FA-Systems-Operon/Operon/issues/58)) | [#185](https://github.com/FA-Systems-Operon/Operon/pull/185), [#193](https://github.com/FA-Systems-Operon/Operon/pull/193) | 50% or more |
| Approve and reject drafts | US 4.3 ([#61](https://github.com/FA-Systems-Operon/Operon/issues/61)) | [#188](https://github.com/FA-Systems-Operon/Operon/pull/188), [#190](https://github.com/FA-Systems-Operon/Operon/pull/190), [#196](https://github.com/FA-Systems-Operon/Operon/pull/196) | 50% or more |
| Audit trail recording and audit log view | US 4.4 ([#69](https://github.com/FA-Systems-Operon/Operon/issues/69)) | [#191](https://github.com/FA-Systems-Operon/Operon/pull/191), [#202](https://github.com/FA-Systems-Operon/Operon/pull/202), [#204](https://github.com/FA-Systems-Operon/Operon/pull/204) | 50% or more |
| Sign-in, invitations and sessions | US 5.1 ([#136](https://github.com/FA-Systems-Operon/Operon/issues/136)) | [#182](https://github.com/FA-Systems-Operon/Operon/pull/182), [#183](https://github.com/FA-Systems-Operon/Operon/pull/183) | 50% or more ([#183](https://github.com/FA-Systems-Operon/Operon/pull/183)); [#182](https://github.com/FA-Systems-Operon/Operon/pull/182) undeclared |
| Role-based access | US 5.2 ([#142](https://github.com/FA-Systems-Operon/Operon/issues/142)) | [#283](https://github.com/FA-Systems-Operon/Operon/pull/283), [#285](https://github.com/FA-Systems-Operon/Operon/pull/285) | 50% or more |
| Limit users to their assigned clients | US 5.3 ([#147](https://github.com/FA-Systems-Operon/Operon/issues/147)) | [#230](https://github.com/FA-Systems-Operon/Operon/pull/230), [#238](https://github.com/FA-Systems-Operon/Operon/pull/238), [#286](https://github.com/FA-Systems-Operon/Operon/pull/286), [#289](https://github.com/FA-Systems-Operon/Operon/pull/289) | 50% or more (`ClientAccessPage` files: Below 50%) |
| Redaction and traceable model runs | US 6.2 ([#174](https://github.com/FA-Systems-Operon/Operon/issues/174)) | [#170](https://github.com/FA-Systems-Operon/Operon/pull/170), [#284](https://github.com/FA-Systems-Operon/Operon/pull/284) | 50% or more |
| Trustworthy evidence in drafts | US 6.6 ([#229](https://github.com/FA-Systems-Operon/Operon/issues/229)) | [#172](https://github.com/FA-Systems-Operon/Operon/pull/172), [#236](https://github.com/FA-Systems-Operon/Operon/pull/236), [#239](https://github.com/FA-Systems-Operon/Operon/pull/239) | 50% or more ([#239](https://github.com/FA-Systems-Operon/Operon/pull/239)); [#172](https://github.com/FA-Systems-Operon/Operon/pull/172) "~50% or more" and [#236](https://github.com/FA-Systems-Operon/Operon/pull/236) "~40%" |
| Brain client page (in progress) | US 6.3 ([#175](https://github.com/FA-Systems-Operon/Operon/issues/175)) | [#290](https://github.com/FA-Systems-Operon/Operon/pull/290) | 50% or more |
| Feature flags for unfinished pages | US 6.3 ([#175](https://github.com/FA-Systems-Operon/Operon/issues/175)) | [#192](https://github.com/FA-Systems-Operon/Operon/pull/192) | 50% or more |
| Model hosting comparison and Gemini provider | US 6.5 ([#220](https://github.com/FA-Systems-Operon/Operon/issues/220)) | [#288](https://github.com/FA-Systems-Operon/Operon/pull/288) | 50% or more |

> [CONFIRM] Owner of [#119](https://github.com/FA-Systems-Operon/Operon/pull/119) and [#182](https://github.com/FA-Systems-Operon/Operon/pull/182): these pull requests have no AI declaration. State the level here and in the file headers.

> [CONFIRM] Ririkard: [#172](https://github.com/FA-Systems-Operon/Operon/pull/172) ("~50% or more") and [#236](https://github.com/FA-Systems-Operon/Operon/pull/236) ("~40%") don't use one of the three course levels. Say which level applies, likely "50% or more AI-generated" and "Below 50% AI-generated".

## Traceable examples

The twelve examples below cover 11 of the 19 features listed above. Each links its pull request and the commit that fixed the problem, and says what AI assisted with, how the code was verified, and what problems were found and corrected.

### 1. Redaction before model calls (US 6.2, [#170](https://github.com/FA-Systems-Operon/Operon/pull/170))

AI drafted the redaction layer that swaps each email address and phone number for a numbered token before every model call and restores it in the reply (`backend/src/ai/redaction.py`), along with its tests. The pull request declares 50% or more.

**Verified by:** unit tests for redaction and restoration, and a review by n-noc, who ran it against a synthetic onboarding document. **Problems and corrections:** the review found that phone numbers split across an escaped line break (`\n`) slipped through redaction, and that restoring a number containing a line break could make the JSON reply invalid. They were fixed in [`5d0f6cb`](https://github.com/FA-Systems-Operon/Operon/commit/5d0f6cbe502d149935438b96484a7bc0ba5cef86) and [`47a92a6`](https://github.com/FA-Systems-Operon/Operon/commit/47a92a6d512c37fa263778edc09fb5a2686012c7), with tests added for each.

### 2. Sign-in pages and session handling (US 5.1, [#183](https://github.com/FA-Systems-Operon/Operon/pull/183))

AI helped build the sign-in, invite and session handling in the frontend (`App.tsx`, `auth.ts` and the sign-in pages). The pull request declares 50% or more and lists the AI-assisted files.

**Verified by:** frontend tests and a review by 2Nony3. **Problems and corrections:** the review found two session bugs. A slow initial session check could finish after a successful sign-in and send the user back to the login page, and logging out after the session had already expired showed an error instead of returning to login. Both were fixed in [`b80c8fa`](https://github.com/FA-Systems-Operon/Operon/commit/b80c8faa97c62ed01f994fa41ff1eb5571dcb323), with regression tests, before 2Nony3 approved. A test configuration value committed by mistake was also reverted.

### 3. Draft editing with versioned saves (US 4.2, [#186](https://github.com/FA-Systems-Operon/Operon/pull/186) and [#193](https://github.com/FA-Systems-Operon/Operon/pull/193))

AI helped write the save path for reviewer edits: corrections are validated, a stale draft is refused with a 409, and the edit is saved as a new version (`review_edits.py`, `draftEdits.ts`, `ReviewDraftPage.tsx`). Both pull requests declare 50% or more.

**Verified by:** backend and frontend tests, and a review by Jana El Madhoun. **Problems and corrections:** the first version ([#186](https://github.com/FA-Systems-Operon/Operon/pull/186)) cleared the missing-information and conflict markers for the whole draft as soon as any field was edited. The review asked to keep the original assessment and remove markers only for the edited fields. The fix is in [`7b331b3`](https://github.com/FA-Systems-Operon/Operon/commit/7b331b38ea2bb568dcbfed9fba00bf7797334062). [#186](https://github.com/FA-Systems-Operon/Operon/pull/186) was closed and the corrected version was merged as [#193](https://github.com/FA-Systems-Operon/Operon/pull/193), with tests that markers survive edits, saves and reloads.

### 4. Review draft page (US 4.1, [#167](https://github.com/FA-Systems-Operon/Operon/pull/167) and [#168](https://github.com/FA-Systems-Operon/Operon/pull/168))

AI helped build the draft detail API and the review page that matches every field to its evidence, flags and source file. Both pull requests declare 50% or more.

**Verified by:** the review acceptance tests ([#169](https://github.com/FA-Systems-Operon/Operon/pull/169)) and a review by A1iBA. **Problems and corrections:** the review found that the page called `forEach()` on `needs` and `goals` without checking they were arrays, which would crash the page for a profile saved through the edit API. It also found that the page claimed quotes were matched word for word even for edits that are not re-checked. Both were fixed in [`89d0160`](https://github.com/FA-Systems-Operon/Operon/commit/89d016083fc0e541278b52b058decf7736d2f70d), in the UI pull request ([#168](https://github.com/FA-Systems-Operon/Operon/pull/168)).

### 5. Client access admin screen (US 5.3, [#238](https://github.com/FA-Systems-Operon/Operon/pull/238))

AI assisted with parts of the admin screen that grants and revokes client access (`ClientAccessPage.tsx`, `api.ts`) and its tests. The pull request declared 50% or more for all its files together; the file headers record the author's per-file estimate, which is Below 50% for `ClientAccessPage.tsx` and `ClientAccessPage.test.tsx`.

**Verified by:** frontend tests, SonarCloud, and a review by n-noc. **Problems and corrections:** the review found that revoking an admin's assignment wrongly said the admin would lose access, although admins can see every client, and SonarCloud flagged the user ID in an API path. Since [`c08401a`](https://github.com/FA-Systems-Operon/Operon/commit/c08401a56e0bc25656ad02f81e409f79b063ed00), the screen shows that admins have access to all clients, the ID is validated, and the Sonar check passes.

### 6. Whole-word quote matching (US 6.6, [#236](https://github.com/FA-Systems-Operon/Operon/pull/236))

AI helped change evidence matching so a quote must match whole words, after a quote that only matched part of a word ("is for every") was accepted as evidence ([#181](https://github.com/FA-Systems-Operon/Operon/issues/181)). The pull request declares "~40%", which corresponds to Below 50% AI-generated [CONFIRM with Ririkard].

**Verified by:** tests for the three cases in [#181](https://github.com/FA-Systems-Operon/Operon/issues/181), including the original bug and punctuation handling, run without calling a model, and a review by A1iBA. **Problems and corrections:** the earlier matcher ([#172](https://github.com/FA-Systems-Operon/Operon/pull/172)) ignored case and spacing but still accepted partial-word matches, which is the bug this pull request corrected in [`373fd39`](https://github.com/FA-Systems-Operon/Operon/commit/373fd39e17cefd393881ad9caf4479b805cb2cf4). The reviewer also asked for confirmation that the baseline transcripts still produce drafts through the app before closing the issue.

### 7. Model run tracking (US 6.2, [#284](https://github.com/FA-Systems-Operon/Operon/pull/284))

AI helped record the model, prompt version, tokens and time for every run, including the migration, a `RecordingProvider` wrapper, tests and the README section. The pull request declares 50% or more.

**Verified by:** backend tests and a review by Ana Rostam. **Problems and corrections:** while building it, the team found that the redaction wrapper dropped token counts, which was fixed in [`26ee00e`](https://github.com/FA-Systems-Operon/Operon/commit/26ee00e0bcae06b69f8d82bdcedb9459cc9e4f57). The review also noted that automatic retries overwrite the previous attempt's calls, tokens and time, which matters for monthly cost limits; this is being handled in [#313](https://github.com/FA-Systems-Operon/Operon/pull/313).

### 8. Prompt comparison study (US 2.2, [#128](https://github.com/FA-Systems-Operon/Operon/pull/128))

Claude Code generated most of the comparison script that runs both prompts and blinds the outputs (`ai/compare.py`) and its tests, and a smaller part of the Brain-assisted prompt (`ai/brain_prompt.py`). The pull request declared 50% or more overall; the file headers are 50% or more for `compare.py` and the three test files, and Below 50% for `brain_prompt.py`.

**Verified by:** tests that check the prompts differ only in the added context and that paired outputs are saved and blinded, plus blinded scoring against hand-written reference answers. **Problems and corrections:** no bug in the generated code is recorded for this pull request. The scoring sheet first used the wrong scale (an overall 0 to 1 rating instead of the number of items found); this was corrected in [`544844d`](https://github.com/FA-Systems-Operon/Operon/commit/544844d9ea21399cf6cbd420c42c1fa0f3c94aec). The review by MaxGrabs also pointed out two limits that are still open: the run metadata does not record the Ollama version, and a prompt longer than the model's context window could be cut off without a warning.

### 9. Model hosting comparison (US 6.5, [#288](https://github.com/FA-Systems-Operon/Operon/pull/288))

Claude Code helped write the Gemini provider (`backend/src/ai/gemini.py`), the changes to the evaluation script, their tests and the cost comparison. The pull request declares 50% or more.

**Verified by:** tests with a fake Gemini API, evaluation runs on nine synthetic cases, and a review by 2Nony3. **Problems and corrections:** the review found that a retried model call wasn't counted in the report, that one result was listed without its source, and that the write-up claimed more about answer quality than the data supported. All three were fixed in [`b3a7b8b`](https://github.com/FA-Systems-Operon/Operon/commit/b3a7b8bcfff5840e19448cae376135e4222fef24), with a regression test for the retry count.

### 10. Audit trail recording (US 4.4, [#191](https://github.com/FA-Systems-Operon/Operon/pull/191))

AI helped build the append-only audit log, which writes each event in the same transaction as the action it records. The pull request declares 50% or more.

**Verified by:** backend and frontend tests, and reviews by wassdak, who ran the branch, and jana-madhoun. **Problems and corrections:** uploading a file and starting a draft returned a 403 error, because the frontend did not send the CSRF token the new sign-in check requires. The tests had missed it because they replaced the real sign-in. The fix is in [`4dcc4f4`](https://github.com/FA-Systems-Operon/Operon/commit/4dcc4f47ad8512c1e373ee0d8e81cedf48df4f52), with a test that goes through a real sign-in. The review also found that action names were free text, so a typo would create a new action; [`66e688c`](https://github.com/FA-Systems-Operon/Operon/commit/66e688c8fd72724f736b8bc66a18c4a15d56b9ea) limits them to a fixed list.

### 11. Approve and reject drafts (US 4.3, [#188](https://github.com/FA-Systems-Operon/Operon/pull/188) and [#190](https://github.com/FA-Systems-Operon/Operon/pull/190))

AI helped build the approve and reject actions on the review page and their API routes. Both pull requests declare 50% or more.

**Verified by:** backend and frontend tests, and reviews by n-noc. **Problems and corrections:** the review found that an older approval route still accepted approvals without signing in and with any approver ID, bypassing the new permissions, and that Approve could be clicked while a rejection was still being sent. Both were fixed in [`e5fb47f`](https://github.com/FA-Systems-Operon/Operon/commit/e5fb47f2f67093a59c3a197feda50c300373a111). The same clash between Save and Reject was fixed in [`b21d8e4`](https://github.com/FA-Systems-Operon/Operon/commit/b21d8e42d08731d7f4860d55d89eddcd9b5cf063). Tests cover each case.

### 12. Brain client page (US 6.3, [#290](https://github.com/FA-Systems-Operon/Operon/pull/290))

AI helped build the Brain client list, the client page and the profile version history. The pull request declares 50% or more.

**Verified by:** frontend and backend tests, and reviews by wassdak and HugoMoslener. **Problems and corrections:** staff saw an error with a retry button that could never work, because version history is limited to reviewers and admins. They now see a message explaining that ([`4535e96`](https://github.com/FA-Systems-Operon/Operon/commit/4535e9643c9d0699994feb472a52c0a04f8ba6be)). After the merge, one Brain page test failed on `main`, because `main` had changed since the checks last ran. [#306](https://github.com/FA-Systems-Operon/Operon/pull/306) fixed it by showing the Add sources link only to the roles that can use it.

## Keeping this file current

Add an entry when a pull request adds or changes a substantive feature with substantial AI help. Use the same level as the pull request and the file headers.
