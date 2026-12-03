# First Resolve lesson — authoring specification v0.1
Status: draft for integration, not executable JSON. ChatGPT owns curriculum; Codex must report actual validator schema and supported action/check types before JSON publication.

## Lesson R001: Рабочие страницы — Cut и Edit
Audience: beginner; language ru; target tested application version 18.6.6.7 Free. Use disposable project only.
Objective: student understands page navigation and can switch to Edit without changing media or timeline.
Precondition: selected Resolve window uniquely identified, foreground, Cut page confirmed by live API if available or verified UIA toggle. No modal dialog. If unknown, stop and request manual setup.
Target: Edit page selector, observed AutomationId suffix buttonConformPanel; full locator from sanitized passport, unique match required. Suffix alone is not authorization to click. Confirm semantics in real window.
Teaching text: «В нижней части окна находятся рабочие страницы. Cut предназначена для быстрого монтажа, Edit — для более подробной работы с монтажной шкалой. Сейчас перейдём на Edit».
Demo: highlight verified target using stock 3.5 s pulse; perform one approved navigation action through tested UI adapter. Explain before action. No project mutation. Verify page if supported.
Reset: «Нажми Cut в нижней части окна. Ctrl+Z для переключения страниц не нужен». Check Cut if available, otherwise explicit student confirmation.
Practice: «Теперь самостоятельно нажми Edit». No automated input during practice.
Result: GetCurrentPage == edit, or verified UIA toggle if reliable; otherwise self-reported, not verified. Student chooses repeat or next. Repeat requires reset. Stop cancels pending action and overlay, no further input.
Report: lesson/step ID, outcome confidence, attempts, repeat count, elapsed time, sanitized error code; no project name or media paths.

## Acceptance
Static validator pass is not live acceptance. Test missing/ambiguous target, focus loss, stop before action, wrong starting page, unsupported API, successful demo/reset/practice. No AI needed for normal run. No automatic repair. Codex reports actual supported mechanisms and limitations, owner separately approves GUI actions.
