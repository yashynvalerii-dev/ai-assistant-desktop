# AI Desktop Teacher — product and release plan
2026-12-03. Owner-approved direction; implementation and release gates remain pending.

## Roles and workflow
ChatGPT owns architecture, public-source research, curriculum, Russian lesson content, portable data contracts and offline algorithms/review. Codex owns local integration, Windows-specific implementation, diagnostics, compatibility checks and packaging. Owner approves installations, live GUI/input, release and merges. No graphical lesson authoring tool is required for MVP: ChatGPT authors JSON. Codex is optional technical support during normal learning, not a per-step inference engine.

Student installs supported application and a prebuilt teacher release, selects course/language, learns in a test project. Initial bootstrap instructions for Codex are optional assistance, not a mandatory dependency of final product. No promise of universal compatibility. Normal lessons run locally without AI requests.

## Architecture
Scanner (WinApp CLI/UIA), Passport Builder, Lesson Validator, Lesson Runner, application adapters (Resolve Lua Bridge), highlight/action adapter, Student Profile, Learning Reporter, Diagnostic Manager. Passport is static evidence, not live state. Prefer internal API for project state, UIA for live targets, local vision only where necessary, AI as last resort. Short reversible demonstrations; student manually resets and repeats; no input during practice. Optional read-only checks distinguish verified, self-reported and unknown outcomes. Stop/focus/unique target/freshness checks fail closed. No arbitrary executable lesson code. Russian explanations separate from ASCII bridge data for MVP.

Reports: local progress, attempts, hints, timings, verification confidence and errors; explicit export to ChatGPT, no automatic background transmission. Diagnostic package includes minimal sanitized context and optional Codex request. No global keylogging, private project files, credentials or raw screenshots in public repo. Automatic repair or upload requires approval.

## Release roadmap
1. Finish T-006 (#9) Calculator runner and review PR #7 safety; PR #8 remains separate. Do not overwrite local work or merge without owner review.
2. T-007 (#10): adapt audited Lua bridge, preserve original clone, read-only first, bounded session and separate live-test approval.
3. T-008 (#11): reuse existing Passport Builder and Lesson Validator kits from owner PC; audit and integrate, synthetic fixtures only. ChatGPT supplies lesson content and contracts; Codex handles local compatibility and integration.
4. Alpha acceptance: one real Resolve lesson in a disposable project, demonstration/reset/practice/confirmation/Stop, no AI calls during normal execution. Check failure paths, cleanup and reproducibility. No claim of completion until owner test.
5. Portable Windows x64 release: pinned dependencies, separate runtime environments where necessary, no requirement to install Python or Codex for ordinary use if packaging succeeds. Test clean Windows environment, no admin by default, offline normal lesson, license inventory and third-party redistribution rights. Do not bundle Resolve itself.
6. Installer candidates PyInstaller and Inno Setup; verify compatibility first, especially dual Python runtimes, native DLLs, Tk and Windows-MCP. GitHub Actions build/test; versioned GitHub Releases with SHA256 manifest, provenance, release notes, rollback instructions. Signing strategy and SmartScreen limitations documented; no silent updates.
7. Module Manager: independently versioned core, application adapters, passports and courses, compatibility manifest, integrity validation, explicit update consent and rollback. Student data outside install directory. No arbitrary executable downloads from course content.
8. Website/catalog after alpha and packaging acceptance. GitHub hosting initially, subject to quotas and licenses; no server needed for local lessons.

## Handoff evidence
Owner ran Passport Builder kit and reported both output hashes; owner ran Lesson Validator kit and reported eight passing tests. These are prototype results, not full runtime acceptance. Original source kits remain on owner PC; do not reconstruct or publish raw private fixtures. Audit before public code integration. Current priority is local T-006 completion, then bridge and integration; packaging is not authorized yet.

## Owner clarification — 2026-12-04
The three levels are autonomous teacher/Runner, owner-invoked OpenAI Computer Use rescue, and Codex platform development. Normal lessons remain AI-free. Diagnostic transfer and rescue-report import are manual, previewed, bounded and independently revalidated before resume. Shared event/state proposal: [HYBRID_LEARNING_PROTOCOL.md](HYBRID_LEARNING_PROTOCOL.md); reuse Student Profile/Reporter, Recovery Manager and Diagnostic Manager responsibilities rather than create duplicate subsystems.
Issue #16 bridge/scheduling experiments are paused; research is preserved. No new API service, automatic ChatGPT control or paid inference integration is authorized. Current review and proposed next technical task: [PROJECT_STATE_REVIEW_2026-12-04.md](PROJECT_STATE_REVIEW_2026-12-04.md). Earlier roadmap entries describe intended dependencies, not completed PR merges or universal runtime capability.
