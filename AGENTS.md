# LoopTalr Workspace Agent Rules

## Plan Presentation Standard

Whenever creating or updating an implementation plan for user review in this repository:

1. **Save as a reviewable Markdown file** under `docs/plans/` (e.g., `docs/plans/implementation-plan.md` or `docs/plans/<feature-slug>.md`).
2. **Use this consistent section order** so the user can review and comment predictably every time:
   - `# <Plan Title>`
   - `## 1. Goal & Aligned Decisions` (table of key choices and environment context)
   - `## 2. Functional Requirements` (numbered `FR-1`, `FR-2`, ... for easy inline referencing)
   - `## 3. Non-Functional Requirements` (numbered `NFR-1`, `NFR-2`, ... including explicit constraints)
   - `## 4. System Architecture` (Mermaid diagram + scalability/OS notes)
   - `## 5. Key Design Evaluations` (trade-off tables, pros/cons, and recommendations)
   - `## 6. UX Flow & Progress Transparency`
   - `## 7. Data & Persistence Model`
   - `## 8. Proposed Directory Structure`
   - `## 9. Phased Roadmap & Estimated Effort`
   - `## 10. Verification Plan` (Automated + Manual checks)
   - `## 11. Review Comments` (dedicated section where the user can add notes/questions)
3. **Wait for explicit user approval** after linking the `.md` plan in chat before writing application code.

## Verification & Walkthrough Standard

After completing any phase or feature in this repository:

1. **Run-Test & Screen Capture on Current Machine**: Always run the automated test suite (`pytest`), frontend typecheck/build (`tsc --noEmit` + `vite build`), a live local run-test (booting the actual server, probing live endpoints/SPA on `127.0.0.1`, and stopping it cleanly), and capture up-to-date screenshots of the running app into `docs/screenshots/` before reporting completion.
2. **Single Canonical End-User Walkthrough (`docs/walkthrough.md`)**: Maintain **one** living, end-user-facing walkthrough at `docs/walkthrough.md` written as an engaging, instructional product guide/showcase (value proposition, visual step-by-step tour with embedded `docs/screenshots/*.png`, quick-start guide, and feature roadmap). Do **not** create scattered or duplicated walkthrough files (e.g., no `walkthrough-phase2.md`, `phase3-walkthrough.md`, etc.). When `docs/walkthrough.md` already exists, update the relevant sections in place so it always reflects the current state of the repository.

## Release Process Standard

Whenever preparing a release, bumping versions, creating release tags, drafting release notes, or updating release CI/packaging:

1. **Follow the Project Release Skill**: Read and follow [`.agents/skills/release-process/SKILL.md`](.agents/skills/release-process/SKILL.md) (SemVer 2.0.0 across all 5 version-bearing files, `main` + annotated `vX.Y.Z` tags, GitHub Actions build/packaging matrix).
2. **Release Notes Template & Review Gate**: Draft release notes using [`.agents/skills/release-process/resources/release-notes-template.md`](.agents/skills/release-process/resources/release-notes-template.md) and present them to the user for review and finalization before publishing any GitHub Release.

## Runtime Diagnostics & Desktop Build Standard

1. **Diagnostic-ID-First Triage**: Whenever the user reports a runtime error or shares a screenshot containing a `Diagnostic ID` (`trace_id`), search `%LOCALAPPDATA%\LoopTalr\logs\looptalr.log` (Windows) or `~/Library/Application Support/LoopTalr/logs/looptalr.log` (macOS) for that exact `trace_id` before proposing or implementing a fix.
2. **Windows Desktop Rebuild & Smoke-Test**: After completing fixes that affect the packaged desktop app on Windows, follow [`.agents/skills/windows-desktop-build-debug/SKILL.md`](.agents/skills/windows-desktop-build-debug/SKILL.md) to rebuild `dist/LoopTalr` and verify with `--smoke-test` (or explicitly note if `dist/LoopTalr` has not been rebuilt yet).
