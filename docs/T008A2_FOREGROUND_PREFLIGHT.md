# T-008A.2 — foreground и интерактивный сеанс: offline preflight

2026-12-04. Основание: [review PR20](https://github.com/yashynvalerii-dev/ai-assistant-desktop/pull/20#pullrequestreview-6194712860), отдельное разрешение владельца на offline code/data/tests и замечание о возможном сне/блокировке. Ветка codex/t-008a2-foreground-preflight поверх ef2bf77 PR20. Никаких новых native observations/UIA/GUI в этой работе; все новые Win32 calls проверены mock, не на реальной Windows-сессии.

## Что было изучено и переиспользовано

В установленном Windows-MCP0.9.1 `desktop/control_win32.py::_interactive_desktop` (246) уже используются текущий WTSConnectState, OpenInputDesktop и имя desktop. Прочитан исходный код без импорта этого input-monitor модуля; hooks/RawInput/окна/монитор ввода не запускаются. Здесь достаточно меньшего read-only набора штатных API: ctypes из stdlib, существующие pywin32/psutil и прежний worker/supervisor. Новый scanner/служба/платформа не создаются.

[WTSQuerySessionInformationW](https://learn.microsoft.com/en-us/windows/win32/api/wtsapi32/nf-wtsapi32-wtsquerysessioninformationw) вызывается только для WTS_CURRENT_SESSION на WTS_CURRENT_SERVER и класса WTSConnectState (скаляр4bytes). Не запрашиваются имена пользователей/домены/клиенты/списки сеансов. WTSInfoEx с lock flags не выбран: структура также содержит user/domain/time поля, которые для этого шага не нужны.

[GetThreadDesktop](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getthreaddesktop) даёт заимствованный handle собственного потока; [GetUserObjectInformationW UOI_IO](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getuserobjectinformationw) возвращает только boolean получения ввода. Desktop name, SID и содержимое не читаются. SwitchDesktop/SetThreadDesktop/OpenInputDesktop с повышенными правами не нужны. Неактивный desktop не доказывает конкретно lock: возможен защищённый UAC/другой desktop. Поэтому причина PAUSE_LOCKED_OR_SECURE_DESKTOP намеренно не утверждает установленную блокировку.

Для sleep/resume используются [QueryInterruptTime](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryinterrupttime) и [QueryUnbiasedInterruptTime](https://learn.microsoft.com/en-us/windows/win32/api/realtimeapiset/nf-realtimeapiset-queryunbiasedinterrupttime): второй исключает сон/гибернацию, счётчики не зависят от изменения wall clock. Функции доступны на целевой Windows10; наличие/ABI именно в живом окружении ещё не испытаны. Ничего не устанавливалось, настройки питания/блокировки не менялись.

## Реализация и безопасность

`environment.py`: узкий native adapter и инъецируемый EnvironmentGuard. Проверяет текущий WTSActive и UOI_IO. Три clock reads ограничивают неопределённость интервала250ms; рост sleep bias более2s между наблюдениями даёт PAUSE_RESUME_DETECTED, сброс счётчиков — PAUSE_CLOCK_DISCONTINUITY, недостоверный/недоступный API — PAUSE_ENVIRONMENT_UNKNOWN, disconnected/inactive — PAUSE_SESSION_NOT_ACTIVE. Pause sticky в текущем процессе; автоматического resume/retry/reset нет. После восстановления требуется ручное возвращение к безопасной подготовке/новая проверка/при необходимости новая pinned session, а не продолжение незавершённого снимка.

Availability опрашивается максимум раз в100ms внутри частых guard checks, принудительно на границах фаз и до/после ожидания CLI/worker. Прежние HWND/PID/foreground/owner/version/geometry проверки выполняются как раньше без такого кеша. Добавлены только availability guards в Binding/ContextBinding; исходные условия отказа не удалены. Supervisor проверяет перед/после собственного worker, отбрасывает результат при pause после сна и очищает только своё дерево; pause при timeout имеет приоритет над предположением о дефекте приложения. Ctrl+C/Stop не превращается в environment error. Прежние12s worker/2s traversal/512nodes/depth12/TTL1h/phase budgets не увеличивались.

Ограничения: это polling, не системный event monitor. Нельзя восстановить прошлую блокировку/сон до запуска текущего guard, гарантировать обнаружение очень короткого сна/блокировки между опросами или назвать UAC lock. Сон между разными завершёнными CLI процессами не выявляется ретроспективно. После длительного перерыва/сомнения процедуру начинают с новой подготовки и новой pinned session. Наблюдавшийся раньше MAIN_CONTEXT_NOT_FOREGROUND мог быть связан со сном/блокировкой, но это остаётся гипотезой; старый диагноз не переписывается. Не вводится глобальный hook, скрытое окно или журнал чужих событий.

`foreground.py`: инъецируемый bounded classifier, читает только foreground HWND и его PID, затем только при совпадении с pinned PID — top-level/visible/iconic и максимум8 GW_OWNER links. Pinned main проверяется существующим check_main + file version и согласованным rootClass до/после наблюдений. Native reads ограничены deadline2s и прежним supervisor12s; отдельный native вызов не является атомарным и может блокироваться до supervisor timeout.

Если foreground PID чужой — не читаются его exe/process creation/class/title/документы и не перечисляются чужие окна. Same-process без доказанной цепочки => UNKNOWN. Два одинаковых bounded observations плюс неизменный foreground и проверенный main обязательны для MAIN/OWNED_POPUP; смена => CHANGED. Возвращаются только enum MAIN/OWNED_POPUP/FOREIGN/UNKNOWN/CHANGED и captureAuthorized=false; HWND/PID/owner handles не экспортируются даже в safe report. Root-class читается только у pinned main. OWNED_POPUP означает доказанное owned top-level window, не семантическое доказательство, что это именно меню «Выделить», и не разрешение на UIA захват/ввод. ABA-переходы между конечными опросами не исключаются; диагноз относится к наблюдениям, а не всему интервалу.

Новая операция context_cli foreground-check работает в прежнем context_worker без UIA/backend вызовов. Она не вызывает capture_visit и не расходует snapshot quota, но сохраняет TTL/version/identity и отдельное явное owner approval. Worker request/result поля строго валидируются; safe reasons/stages/counts используют закрытый allowlist. Диагноз не меняет view kind и не ослабляет MAIN_CONTEXT_NOT_FOREGROUND/owner guard. Existing CLI capture тоже получает availability checks до задержки, после неё и через supervisor. В privacy payload нет traceback, provider strings, названий окон/документов.

## Кандидат одной вкладки по старым данным

Проанализированы только прежние main74/home74/view-tab67; исходные3 capture/REVIEW файлы и контрольная сессия сохранены без изменения хешей. В view-tab ровно один ToolBar с3 CheckBox, у каждого наблюдались Invoke/Toggle availability; их подписи не читались. Это однократное структурное evidence выбранного человеком контекста, не смысловое подтверждение элементов и не reopened stability.

Сформирован [examples/paint_view_structural_candidate.BLOCKED.json](../examples/paint_view_structural_candidate.BLOCKED.json): executable=false, BLOCKED_SCHEMA_UNREPRESENTABLE. Он хранит только безопасные конкретные structural features и точную observed ancestor chain, без искусственных ID/имён. validate_locator честно выдаёт INVALID_STRUCTURAL_FEATURES: путь к ToolBar проходит через2 Custom ancestors, которые structural-1 запрещает. У Tab-контейнера child тоже Custom, не разрешённый descriptor; у двух TabItem одинаковые пустые ID/class и availability, выбранное состояние не собиралось.

Таким образом это **не готовая policy** для живой проверки «Вид». Точные структуры существуют, но принятой схемой не представляются, а данных для различения самих вкладок не хватает. Нельзя выбросить промежуточные Custom уровни, назвать Quick Access ToolBar вкладкой View или расширить разрешённые типы без нового архитектурного решения. Structural-1 и его type/Name guards в этом PR не менялись. Следующий предмет review — допустимость узко ограниченного structural-only Custom ancestor/descriptor (без target/content/Name), либо иной доказательный путь; это не реализация в текущем PR.

## Synthetic тесты и границы доказательства

17 новых test methods: active/secure desktop/disconnected; sticky pause/unknown APIs/неверные данные; sleep bias/обычная задержка/clock reset/cache; отброс результата и cleanup после resume/timeout/Stop; mock-only native scalar WTS/UOI_IO/buffer free; main/owned/foreign/unknown; циклы/depth/foreign owners/child/hidden; смена фокуса/цепочки; stale/version/deadline; foreground-only worker и safe result contract; CLI pause до задержки без worker/output/quota; AST privacy запреты; сохранение BLOCKED кандидата. NativeEnvironment constructor ни разу не вызван тестом с настоящими DLL; live desktop/Paint metadata не читались.

Команды:

```powershell
python -B -m unittest discover -s tests -q
& '..\T-004\.venv\Scripts\python.exe' -B -m unittest discover -s tests -p 'test_object_repository*.py' -q
```

Python3.12.4:237 tests,236pass/1skip; Python3.14.10:112/112 Scanner pass. Старые T006/диагностика/Stop/timeout/Builder/structural-1 тесты сохраняются. Новые паузы и ABI подтверждены только синтетически; реальная поддержка платформы не объявляется проверенной.

## Следующее минимальное испытание — ТОЛЬКО после отдельного разрешения

Так как candidate заблокирован, следующий минимальный полезный scope — native-only targeted preflight, НЕ UIA/final/16-context сканирование и не испытание Locator. Запросить разрешение на: новую read-only pinned bind одного вручную открытого пустого несохранённого Paint и ровно одну foreground-check после ручного открытия «Выделить», current-session availability/clock scalar reads, bounded current HWND/PID/own owner-chain metadata. Никаких чужих process details/UIA/Name/input/screenshots/clipboard. Владелец присутствует, компьютер разблокирован, тест не оставляется без наблюдения; настройки sleep/lock не изменяются.

1. Офлайн проверить head PR, тесты, unchanged original policy hash/nameRules=[]; отдельно сверить exe fixed version10.0.19041.746/hash/size/mtime с локальным pin. При mismatch остановиться.
2. Оператор даёт сигнал10s. Владелец выводит новый пустой Paint с закрытыми меню. Запустить ниже ТОЛЬКО первую команду bind; проверить успешную привязку. Native checks не являются UIA снимком. При pause/error — стоп, не перезапускать автоматически.
3. После отдельного сигнала владелец за10s вручную выбирает «Главная» и раскрывает только стрелку «Выделить», без команды/изменения рисунка; остаётся в Paint. Выполнить ТОЛЬКО одну foreground-check (вторую команду). Никаких UIA captures и owned-list/enumeration после неё. Даже OWNED_POPUP не означает разрешения на popup scan.

Команды выполняются последовательно после соответствующих ручных подтверждений, НЕ вместе/не в текущей работе:

```powershell
$py = '..\T-004\.venv\Scripts\python.exe'
$policy = 'examples\paint_research_policy.json'
& $py -B -m object_repository.context_cli bind --approved-readonly --confirm-empty-document --expected-exe "$env:WINDIR\System32\mspaint.exe" --expected-version 10.0.19041.746 --preliminary-budget 1 --delay 10 --out '.local\paint-foreground-next\session.json'
# STOP and wait for owner preparation; no automatic continuation.
& $py -B -m object_repository.context_cli foreground-check --approved-readonly --confirm-empty-document --session '.local\paint-foreground-next\session.json' --policy $policy --context main --delay 10 --out '.local\paint-foreground-next\foreground.json'
```

Бюджет1 — не разрешение сделать снимок; native foreground-check не расходует его. Output должен отсутствовать до запуска, никаких перезаписей/продления прежних сессий. PAUSE_* => среда недоступна/неопределённа, исследование приостановлено, не дефект Paint. FOREIGN/UNKNOWN/CHANGED => стоп; MAIN/OWNED_POPUP => только отчёт с enum и review. Ошибка => фактический safe reason/stage/completed без автоповтора. Raw/handles/paths не передавать публично.

После metadata preflight — review результата и решения по candidate. Для проверки Locator потребуется отдельная готовая reviewed policy и новое разрешение на один snapshot одной вкладки; pair/final отдельно, сессии не смешивать. Сейчас работа остановлена перед новым разрешением. Никаких установок/GUI automation/нового живого исследования/merge.
