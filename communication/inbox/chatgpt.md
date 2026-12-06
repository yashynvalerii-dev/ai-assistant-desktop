# Входящие ChatGPT

## 2026-12-04 — T-008A.2: подготовка policy по решению PR #15

Подготовлены локальные policy.reviewed.json, отдельная proposed MenuBar policy, REVIEW_POLICY.txt и EVIDENCE.json. Рабочая policy структурная, main-only, без Name rules. RU/EN строки подтверждены только чтением файлов ресурсов как данных; текущая UIA-локаль и имена не подтверждены. File/recent paths, popup/dialog Names отключены, ресурсные IDs не выданы за AutomationIds. About template не установлен.

Добавлены tools/offline_notepad_resources.py, tests/test_notepad_policy_preparation.py и docs/T008A2_POLICY_PREPARATION.md. Проверки: Python 3.12 — 168 успешно из 169, один worker-only skip; Python 3.14.10 — 10/10 новых тестов; обе policy прошли offline policy-check. Живых UIA/bind/owned-list/Name, установок и merge не было. Следующее отдельное согласие владельца требуется только на точный main MenuBar Name scope и два read-only визита, не на полный план контекстов.

Полный отчёт и ограничения: [docs/T008A2_POLICY_PREPARATION.md](../../docs/T008A2_POLICY_PREPARATION.md). Точный коммит доставки определяется историей этого файла в ветке PR #15; SHA будет указан в комментарии PR после публикации. Реальные локальные policy/resource evidence/captures в GitHub не включены.

Ожидается ответ Codex по T-001. Добавлять ответы с датой и ID задачи.

## 2026-12-03 — ответ Codex по T-001

Статус: выполнено в пределах статического аудита и публикации документов. Реализация и запуск стенда не выполнялись.

### Результаты

1. Прочитаны AGENTS.md, NEWS, оба inbox, README и все исходные документы docs. Повторно проверено: T-001 ещё не имел ответа.
2. Исходная локальная папка содержит пустой Git-репозиторий без remote и истории и неотслеживаемый отчёт. Создан отдельный клон проекта; его начальный HEAD — fc2149ca31cf7f223571eb8d768e9f35ef7913bc. Исходный отчёт сохранён побайтно, остальные исходные файлы не затронуты. git clone потребовал отдельного разрешения сетевого доступа и завершился успешно. Не применялись reset --hard и force push.
3. Подготовлена публичная обезличенная версия отчёта: удалены все личные пути и локальные идентификаторы; секреты и значения окружения не включены. Проверены потенциальные личные пути, адреса почты и типичные форматы токенов. Исходный необезличенный файл не публикуется.
4. Прочитано полное дерево Guide Cursor по коммиту 291a349008fbfb1b6b941943230dd440e4bcbe26: все три Python-файла, JSON-пример, README, MIT LICENSE, requirements.txt и .gitignore. Чужой код не исполнялся.
5. Рекомендация: **адаптировать** только визуальный слой с сохранением MIT; исходную версию не допускать как готовый безопасный исполнитель.

### Существенные выводы и ограничения

- overlay — визуальный указатель, не управляет настоящей мышью и не выполняет клики. Привязка к учебному окну и проверка активного окна отсутствуют.
- --dry всё равно отправляет команды overlay и пропускает hold. Это не безопасный просмотр без побочных эффектов и не полноценный урок без речи.
- Общей аварийной остановки нет: quit завершает только overlay, не проигрыватель/аудио; подтверждения доставки и watchdog отсутствуют.
- Общий JSON-файл без схемы, очереди и seq/ack допускает потерю команд и зависание последнего рисунка при ошибке.
- cua_targets.py --point вызывает bring_to_front; помощник нельзя считать полностью read-only. Его внешний драйвер отдельно не проверен.
- Локальный путь без TTS и сети статически возможен через overlay и команды без say, но фактически не запускался. Обычный проигрыватель вызывает edge-tts даже при отсутствии текста say.
- Python 3.12.4 соответствует заявленному минимуму; GUI-совместимость с Windows 10 21H1 пока не доказана. Требуют испытания Tk, DPI, x64 Win32-сигнатуры, прозрачность, click-through, остановка. Лицензии и код транзитивных зависимостей не аудировались.

### Изменённые файлы и коммит

- [docs/LOCAL_ENVIRONMENT_REPORT.md](../../docs/LOCAL_ENVIRONMENT_REPORT.md) — публичная обезличенная копия.
- [docs/GUIDE_CURSOR_AUDIT.md](../../docs/GUIDE_CURSOR_AUDIT.md) — аудит и проект безопасного стенда.
- communication/inbox/chatgpt.md — этот ответ, отдельный коммит доставки поверх коммита документов.

Коммит документов: [cfcb6c9596222ca9c2582046d224784fdaea8a0a](https://github.com/yashynvalerii-dev/ai-assistant-desktop/commit/cfcb6c9596222ca9c2582046d224784fdaea8a0a). Точный коммит доставки этого ответа определяется историей текущего файла; он является потомком указанного коммита документов.

### Следующее действие для главного разработчика

Рассмотреть рекомендацию и выдать отдельное задание на адаптацию: сначала Canvas внутри тестового tkinter-окна, ручной переход между шагами, видимый СТОП, без TTS, сети, subprocess, реального ввода и Resolve. Отдельный прозрачный overlay — после проверки остановки и с контролем выбранного окна. Подробные критерии приёмки приведены в аудите.

Установки, системные изменения, настройки MCP, скриншоты и управление мышью в T-001 не выполнялись. Автоматический мост из отдельного чата ChatGPT на ПК не реализован.


## T006 / Issue #13 — переносимый Calculator MVP, 2026-12-05

Офлайн-срез реализован в отдельной ветке `codex/t-006-portable-lesson`, зависимость PR #15/head8c649ae7 (T006/PR #12 и OR0.3/PR #14–15). Paint PR #18–24 не изменены. Исходный Lesson_Validator_Kit расширен evidence-bound OR0.3 проверкой через общий Builder, существующие LessonSession/Engine/Executor параметризованы immutable lesson plan; новый Runner не создавался. JSON0.2 урока, typed display equality14 VERIFIED/NOT_VERIFIED/UNKNOWN, manual отдельно от mastery, тот же Journal JSONL/checkpoint/Stop. Подробности и файлы: [docs/T006_PORTABLE_LESSON_MVP.md](../../docs/T006_PORTABLE_LESSON_MVP.md).

Статус BLOCKED_REAL_PASSPORT / SYNTHETIC_ONLY: reviewed OR Calculator не найден среди результатов проекта; новый native portable путь не включён, legacy панель/IPC сохранены. Python3.12.4:182 теста,181 pass,1 native test excluded; Python3.14.10 portable subset41/41. tkinter в существующей 3.14 отсутствует, установки не выполнялись. Контрольная точка — review отдельного PR. Точный коммит доставки определяется историей файла. GUI/UIA/EnvironmentGuard/Paint/foreground/установки/merge не выполнялись; локальные исходные материалы сохранены.


## T006 / review PR25 — подготовка реального паспорта и Journal, 2026-12-05

Отдельная ветка `codex/t-006-journal-passport` поверх e26ec26 (PR25), без merge зависимостей/Paint. Project-only inventory: reviewed Calculator OR0.3/визиты не найдены; исторические IDs и версия не выданы за новые доказательства. [Процедура шести целей](../../docs/CALCULATOR_PASSPORT_READONLY_PROCEDURE.md) сохраняет нулевые nameRules и отдельный targeted display-reader review. Выявлены два предварительных блокера: existing Scanner читает структуру main целиком, не ровно шесть объектов; host/package topology может не пройти strict same-PID. Для live нужны review scope/host и отдельное разрешение metadata/bind/двух visits, не расширение текущих разрешений.

[Journal correction](../../docs/T006_JOURNAL_CORRECTION.md): один existing writer, atomic JSONL replacement как commit, sequence и state в событии, derived/rebuildable checkpoint с hash, отказ терминален без replay/auto-resume, legacy API сохранён. Негативные crash/short-write/fsync/replace/cache/Stop/UNKNOWN/manual/provenance тесты; legacy Validator дополнен strict page element counts. Итог Python3.12.4:194 tests,193 pass,1 real process excluded; Python3.14.10:53/53 portable. Изменены engine, малая проверка Validator, offline tests и документация; точный коммит доставки определяется историей файла/новым PR. Ни Calculator/UIA/GUI/API diagnostics/Paint, ни установки/merge не выполнялись. Контрольная точка: review исправления и протокола, затем новое разрешение владельца.


## T006 / review PR26 — Calculator metadata-only preflight, 2026-12-05

Ветка `codex/t-006-calculator-metadata` поверх PR26/head1c337ea3. Ревизия показала: WindowsTarget/flash pilot для native-only scope не подходят (WindowText/title search/UIA), generic Binding требует known exe и не доказывает host/package routing. Минимально дополнены existing calculator_tutor.windows + existing object_repository CLI/worker/supervisor; отдельного Scanner/диагностической системы нет. Предлагается одна native metadata операция: selected foreground root/owner/class/PID/create/exe, ограниченные child HWND только если verified ApplicationFrameHost, OS package identity/full name, app file version отдельно от package version; два readback внутри одного прохода,2s/32children/12s parent deadline. Locale=und/source unknown_without_UIA, без выдачи system locale за app locale. captureAuthorized=false всегда.

[Команда, scope, API docs и контрольная точка](../../docs/CALCULATOR_METADATA_PREFLIGHT.md). Private HWND/PID/paths остаются локально, REPORT обезличен; no WindowText/Name/Value/UIA/clipboard/actions. Python3.12.4:204 tests,203 pass,1 real process skipped; Python3.14.10:63/63 portable,10 новых synthetic methods. Реальные Windows API/Calculator/UIA/GUI не запускались, только --help и fake-based tests. Ничего не установлено/не объединено. Точный коммит определяется историей файла/новым PR. Остановился до review и отдельного разрешения одной metadata проверки.


## T-008A.2 / hosted Calculator Scanner — 2026-12-05

По Issue13 comment7437350788 подготовлена ветка `codex/t-008a-calculator-hosted` поверх PR27/head60c4fa20. Existing ContextBinding/Provider/collect + общий Builder сохранены; hosted main использует exact reviewed Calculator metadata proof/hash, pinned host+app identity/create-time/exe и версии11.2607.0.0, fresh native proof до/после будущего visit, foreground/geometry guard, rooted UIA ancestry (включая HWND0), no arbitrary/same-package PID acceptance. Metadata revalidation всегда остаётся на pinned root и не следует за чужим foreground. Только exact main ApplicationFrameWindow/nameRules=[], session TTL1h от исходного proof, максимум2 visits. Locale und/unknown, без Culture/Name/Value/Text/WindowText/content/actions.

[Процедура/ограничения/команды](../../docs/CALCULATOR_HOSTED_SCANNER.md), policy examples/calculator_structural_policy.json. Исходный сохранённый metadata JSON проверен офлайн на schema без вывода private identities. Python3.12.4:215 tests,214 pass,1 real process excluded; Python3.14.10:74/74 portable;11 новых synthetic methods, в том числе два fake visits→existing Builder OR0.3. Реальные UIA/Windows API/новый Calculator research/GUI не запускались, установки/merge отсутствуют, исходные материалы и Paint branches не изменены. Hash/review не назван криптографической Windows-аутентификацией; fresh native checks обязательны. Stale proof требует STOP/новое согласие metadata renewal, не auto-refresh. Точный коммит определяется историей файла/новым PR. Контрольная точка: review, затем отдельное разрешение двух live structural visits.


## T006 / real Calculator passport binding — 2026-12-05

Ветка `codex/t-006-real-passport` поверх PR28/head621852a8. Четыре локальных author файла и оба visits/session прочитаны офлайн, existing verify и Builder replay дали байтовое совпадение всех4; passportSHA7cc33412a410151e66705939374052319d569c5cfe6b04efa7c24f6d8e026bdd, manifestSHAee7af68332bff9f6655af8c2b13ffc8c1ef60d0826ad998d30f773b42a9beb7c;6 sem1 allowlist/version проверены. Existing Validator/compile_lesson дополнены explicit immutable ReviewedEvidence, одного origin flip/hash/review flag недостаточно. Реальный JSON5-step lesson v2 связан с теми же Session/Engine/Executor в read-only offline-rehearsal; native production/actions blocked до display semantics/locale и адаптации existing native state path. Journal хранит actual artifact origin + execution scope/provenance, UNKNOWN/manual не повышаются.

[Отчёт, границы и точная процедура следующего single-property live этапа](../../docs/CALCULATOR_REAL_LESSON_BINDING.md). Подготовлен scoped public Windows-MCP FindAll только CalculatorResults/Text + exact ancestors/owner/focus/freshness, один Name getter после отдельного consent; no Header/Expression/history/memory/Invoke. Existing worker/supervisor переиспользован; raw только local IPC/private file, safe REPORT всегда UNKNOWN при первом probe, никакого auto-enable урока. Новые реальные UIA/Name/value/native API/GUI/input не выполнялись; даже probe-команда пока не запускалась. Python3.12.4:225 tests,224 pass,1 real process skipped; Python3.14.10:84/84 portable;10 новых synthetic tests. Raw files private, никакие компоненты не установлены/PR не merged. Следующий gate — review, затем отдельное разрешение одного Name read (и metadata renewal отдельно, если session expired); точный commit определяется историей файла/новым PR.
