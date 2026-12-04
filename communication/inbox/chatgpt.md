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

## 2026-12-04 — T-008A.2 embedded view / Paint
В отдельной ветке codex/t-008a2-embedded-view на PR15/8c649ae реализованы generic view, exact static Ribbon rules и отдельные preliminary/final budgets с pin версии/политики. Scanner/Builder/OR0.3 и legacy Notepad/Calculator сохранены. Полный отчёт, ограничения, fixed structural policy и live procedure: [T008A2_EMBEDDED_VIEWS.md](../../docs/T008A2_EMBEDDED_VIEWS.md). Name rules Paint пока пустые: реальных UIA IDs нет, они не выдумываются; final view требует доказанный anchor.
Python3.12 —191 тест/190pass/1skip; Python3.14.10 —66/66 Scanner tests,22 новых view/budget tests. Только synthetic, policy-check/help. Изменены semantics/contexts/CLI/worker/supervisor/export, добавлены тесты и предложение policy; новых библиотек/отдельного сканера нет. Точный коммит будет указан в отдельном PR и Issue13. GUI/UIA live/Paint/input/install/merge не выполнялись; контрольная точка перед live сохранена.


## T-008A.2 — offline diagnostic fix / Ribbon evidence, 2026-12-04

Ветка codex/t-008a2-safe-diagnostics поверх ab7ac6b PR18, отдельный исправляющий PR (commit — head PR). Закрытый allowlist reason/stage/completed в object_repository/diagnostics.py, обновлены оба Scanner workers/supervisor/CLI. T006 safe_error_code и Scanner guards/лимиты/policy/OR0.3 не менялись. 13 новых synthetic test methods: диагностика, timeout/Stop, unknown/private/malformed/oversize input и fail-closed Ribbon evidence. Python3.12:203pass/1skip; Python3.14.10:79/79 Scanner pass. Изменённые компоненты и предложения: docs/T008A2_DIAGNOSTICS_FIX.md. Исправление approved fixed-version процедуры включено в T008A2_EMBEDDED_VIEWS.md.

Три успешных preliminary capture и прочие13 private файлов сохранены без изменения хешей; session4/16, final0, Names0. Первичная причина старой ошибки menu-select неизвестна. Новых UIA/GUI/установок/merge нет. Ribbon locator предлагается как ancestor chain + bounded unordered structural evidence + scoped uniqueness/reopened repeatability/freshness; не реализован и не утверждён для live. Неоднозначные вкладки остаются неподдержанными; Name/RuntimeId/index/coords не превращены в persistent selector. Следующий gate — review fix и предложения архитектором, затем отдельное разрешение владельца на живую проверку.


## T-008A.2 — контроль PR19 и offline structural Locator, 2026-12-04

Контроль menu-select единственный: MAIN_CONTEXT_NOT_FOREGROUND / binding /0, до UIA traversal; новый main74; отдельная session2/2, final0/Names0. Старые3 captures и материалы сохранены, сессии не смешаны. Подробный результат в PR19 comment7415493551. План/criteria до кода — Issue13 comment7415508852.

Отдельная ветка codex/t-008a2-structural-locator поверх511801e PR19, commit — head отдельного PR. Реализация: structural_locator.py + additive semantics/collect_context/context_export, sourceBuilder/Scanner guards/budgets сохранены, version0.2.2 backward accepts0.2.0/0.2.1, OR0.3. Нулевые Name для structural view, strict chain/child multiset/unique/reopened/fresh; indistinguishable unsupported. Windows-MCP0.9.1 и существующие libraries, без новых зависимостей. 16 новых synthetic methods; Python3.12:219pass/1skip,3.14.10:95/95 Scanner pass. Отчёт docs/T008A2_STRUCTURAL_LOCATOR.md. После диагностического контроля новых UIA/GUI не было. Остановлено перед review/отдельным разрешением на live; final/merge/install запрещены.


## T-008A.2 — foreground/environment preflight, 2026-12-04

Отдельная ветка codex/t-008a2-foreground-preflight поверх ef2bf77 PR20 (commit — head отдельного PR). Native-only classifier MAIN/OWNED_POPUP/FOREIGN/UNKNOWN/CHANGED, always captureAuthorized=false; bounded same-process owner chain, foreign PID не приводит к чтению class/exe/title. Current-session WTSConnectState/UOI_IO и sleep-bias checks дают sticky PAUSE_* без автоresume; foreground/owner/identity/version/budgets сохранены, worker/cleanup переиспользованы. Windows-MCP::_interactive_desktop изучен как source, input/hook модуль не импортировался; stdlib/pywin32/psutil, без новых зависимостей.

17 новых synthetic methods; Python3.12:236pass/1skip; Python3.14.10:112/112 Scanner. Новых live/native metadata/UIA/GUI не было. Старые3 Paint snapshots и контрольные материалы сохранены. Candidate View ToolBar+3 CheckBox имеет один observed match, но2 Custom ancestors запрещены structural-1; example.BLOCKED.json non-executable, не придумывались ID и не пропускались уровни. Конкретный пункт архитектурного review: как безопасно представить такие ancestors; сам locator type allowlist не расширен. Report/procedure/ограничения: docs/T008A2_FOREGROUND_PREFLIGHT.md. Следующий возможный gate только с новым разрешением: fresh bind +1 native foreground-check после ручного меню, без UIA. Финальные scans/install/merge не выполнялись.


## T-008A.2 — EnvironmentGuard safe subreasons, 2026-12-04

Ветка codex/t-008a2-environment-diagnostics поверх48e5811 PR21, commit — head отдельного fix PR. PAUSE_ENVIRONMENT_UNKNOWN сохранён; EnvironmentPause.environment_subreason из закрытого enum API/WTS/desktop/UOI_IO/clock/shape/UNKNOWN. Bounded worker IPC/JSON report передают отдельное проверенное поле, не raw exception/PII/GetLastError. Sticky pause и guards/limits сохранены, WTS cleanup не маскирует первичный safe код. ABI проверен по official docs и mocks; не объявляется доказанным источник прежнего live отказа.

17 новых synthetic methods; full mock-only Python3.12:253pass/1skip; Scanner3.14.10:128pass/1skip. Existing real-owned-process/native integration пропущен согласно запрету (исходный test не менялся). Новых native API/Paint/foreground/UIA calls не было. Исходные3 captures и PR21 PAUSE report неизменны, View candidate/structural-1 не тронуты. Report docs/T008A2_ENVIRONMENT_DIAGNOSTICS.md; новый минимальный gate после разрешения — один environment_check в existing worker/supervisor, без Paint/bind/foreground. Новая проверка сейчас не выполнялась, install/merge отсутствуют.


## T-008A.2 — API preparation exact diagnostic, 2026-12-04

Ветка codex/t-008a2-api-preparation поверх1762653 PR22, commit — head отдельного fix PR. NativeEnvironment import/load/export/signature этапы разделены; closed environmentApiStep (19 literal values) привязан к прежнему PAUSE_ENVIRONMENT_UNKNOWN/API_RESOLUTION, sticky/IPC/guards/limits сохранены. Документированные7 функций применимы к Windows10, сигнатуры сверены с Microsoft; реальный отсутствующий symbol пока не доказан, fallback не добавлялся.

13 новых synthetic методов; Python3.12:266pass/1skip; Scanner3.14.10:141pass/1skip. Existing real-owned-process/native integration пропущен по запрету; все новые WinDLL/functions/subprocess mock. Реальных API/Paint/UIA/foreground вызовов не было. Старые native report/3 снимка/blocked View candidate/structural-1 неизменны. Report docs/T008A2_API_PREPARATION_DIAGNOSTICS.md. Минимальный следующий gate с новым разрешением — environment_check --prepare-only, одна подготовка3 DLL/7 exports/signatures, без вызова подготовленных функций/WTS/UOI_IO/clocks/bind. Команда сейчас не запускалась, остановлено перед owner approval; install/merge отсутствуют.


## T-008A.2 — documented QueryInterruptTime API-set route, 2026-12-04

Ветка codex/t-008a2-interrupt-api-set поверх775d95d PR23, commit — head отдельного fix PR. Microsoft Windows10 API list указывает QueryInterruptTime в api-ms-win-core-realtime-l1-1-1.dll с10.0.10240; loader contract documented, без hardcoded KernelBase/ntdll/PE scans. Finite resolver: kernel32 primary, только lookup failure => один exact API-set alternate той же функции/ABI. Signature failure не обходится, unbiased обязателен. PAUSE/sticky/guards/limits сохранены, добавлены safe contract codes/source enum и проверка незаполненных/нулевых/противоречивых clock outputs. Реальная доступность пока не проверена; preparation READY не capability proof.

11 новых synthetic методов; Python3.12:277pass/1skip; Scanner3.14.10:152pass/1skip. Все DLL/functions/probe launches mock; реальных WindowsAPI/Paint/UIA/foreground вызовов не было. Старые3 captures/reports/candidate/structural-1 сохранены. Report docs/T008A2_INTERRUPT_TIME_APISET.md, следующий gate только по новому разрешению — один prepare-only resolver probe (3 DLL + максимум1 API set, максимум8 lookups/7 functions), без вызова подготовленных функций. Команда сейчас не запускалась, остановлено перед owner consent; install/merge отсутствуют.
